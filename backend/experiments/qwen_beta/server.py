"""Local inference server; training and external image URLs forbidden."""

import argparse
import base64
import contextlib
import gc
import hmac
import io
import json
import os
import queue
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from m1_shared_ocr import data, runtime, training
from .neon_auto_training import NeonAutoTrainer, active_checkpoint


OCR_MODEL = "qwen3vl-4b-ocr-lora"
TUTOR_MODEL = "qwen3vl-4b-base-tutor"
OMNI_MODEL = "omniedu-4b-ocr-lora"
MAX_BODY = 42 * 1024 * 1024


def latest_checkpoint(name="qwen"):
    active = active_checkpoint(name)
    if active is not None:
        return active
    paths = sorted((data.ROOT / ".venv/finetune-runs").glob(f"m1_shared_{name}_train_*"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for path in paths:
        result_path = path / "result.json"
        if result_path.exists():
            result = data.read_json(result_path)
            if result.get("status") == "completed" and result.get("purpose") == "train":
                return (path / Path(result["last_checkpoint"]).name).resolve()
    deployed = data.ROOT / ".venv/ocr-deploy/hybrid-20261204-v1" / name / "checkpoint-000144"
    if deployed.is_dir():
        return deployed.resolve()
    raise FileNotFoundError(f"완료된 {name} 본 학습 체크포인트를 찾지 못했습니다.")


def decode_messages(messages):
    from PIL import Image, ImageOps
    if not isinstance(messages, list) or not messages or len(messages) > 32:
        raise ValueError("messages는 1~32개 항목이어야 합니다.")
    result, images = [], []
    try:
        for message in messages:
            if not isinstance(message, dict) or message.get("role") not in {"system", "user", "assistant"}:
                raise ValueError("지원하지 않는 메시지 역할입니다.")
            content = message.get("content")
            if isinstance(content, str):
                result.append({"role": message["role"], "content": content})
                continue
            if not isinstance(content, list):
                raise ValueError("content 형식이 올바르지 않습니다.")
            parts = []
            for part in content:
                if not isinstance(part, dict):
                    raise ValueError("content 항목은 객체여야 합니다.")
                if part.get("type") == "text" and isinstance(part.get("text"), str):
                    parts.append({"type": "text", "text": part["text"]})
                elif part.get("type") == "image_url":
                    value = part.get("image_url", {})
                    url = value.get("url") if isinstance(value, dict) else None
                    if not isinstance(url, str) or not url.startswith("data:image/") or ";base64," not in url:
                        raise ValueError("외부 이미지 URL은 허용하지 않습니다. base64 data URL을 사용하세요.")
                    if len(images) >= 8:
                        raise ValueError("한 요청에 이미지 8개까지 지원합니다.")
                    raw = base64.b64decode(url.split(";base64,", 1)[1], validate=True)
                    if len(raw) > 30 * 1024 * 1024:
                        raise ValueError("이미지는 30MB 이하여야 합니다.")
                    with Image.open(io.BytesIO(raw)) as original:
                        if original.width * original.height > 20_000_000:
                            raise ValueError("이미지는 2천만 픽셀 이하여야 합니다.")
                        image = ImageOps.exif_transpose(original).convert("RGBA")
                    with image:
                        background = Image.new("RGBA", image.size, "white")
                        with background:
                            converted = Image.alpha_composite(background, image).convert("RGB")
                    images.append(converted)
                    parts.append({"type": "image", "image": converted})
                else:
                    raise ValueError("text와 image_url 항목만 지원합니다.")
            result.append({"role": message["role"], "content": parts})
        return result, images
    except BaseException:
        for image in images:
            image.close()
        raise


def validate_request(payload):
    if not isinstance(payload, dict):
        raise ValueError("JSON 객체가 필요합니다.")
    name = payload.get("model", OCR_MODEL)
    if name not in (OCR_MODEL, TUTOR_MODEL, OMNI_MODEL):
        raise ValueError("/v1/models에 표시된 모델 이름을 사용하세요.")
    limit = payload.get("max_tokens", payload.get("max_completion_tokens", 1024))
    if type(limit) is not int or not 1 <= limit <= 2048:
        raise ValueError("max_tokens는 1~2048이어야 합니다.")
    if type(payload.get("stream", False)) is not bool:
        raise ValueError("stream은 boolean이어야 합니다.")
    return name, limit


def validate_listen_host(host, api_key):
    if host not in {"127.0.0.1", "localhost", "::1"} and not api_key:
        raise ValueError("원격 바인딩에는 DIDGO_MODEL_SERVER_API_KEY가 필요합니다.")


class Inference:
    def __init__(self, checkpoint, *, deadline=150, enable_omniedu=False, omniedu_checkpoint=None):
        self.checkpoint = Path(checkpoint).resolve()
        config = data.read_json(self.checkpoint.parent / "run_config.json")
        info, _ = training.checkpoint_info(self.checkpoint, "qwen", config["manifest_sha256"], require_training=True)
        self.configs = {"qwen": config}
        self.checkpoints = {"qwen": self.checkpoint}
        self.model_names = [OCR_MODEL, TUTOR_MODEL]
        omni_identity = None
        if enable_omniedu:
            omni_path = Path(omniedu_checkpoint).resolve() if omniedu_checkpoint else latest_checkpoint("omniedu")
            omni_config = data.read_json(omni_path.parent / "run_config.json")
            omni_info, _ = training.checkpoint_info(omni_path, "omniedu", omni_config["manifest_sha256"], require_training=True)
            if omni_config.get("shared_manifest_sha256", omni_config["manifest_sha256"]) != config.get("shared_manifest_sha256", config["manifest_sha256"]):
                raise ValueError("두 모델의 검수 데이터 분할이 다릅니다.")
            self.configs["omniedu"], self.checkpoints["omniedu"] = omni_config, omni_path
            self.model_names.append(OMNI_MODEL)
            omni_identity = {"model": OMNI_MODEL, "checkpoint": str(omni_path), "adapter_sha256": omni_info["adapter_sha256"]}
        self.deadline = deadline
        self.model, self.processor, self.active_name = None, None, None
        self.lock = threading.Lock()
        self.instance = uuid.uuid4().hex
        self.identity = {"status": "ready", "service": "qwen-beta-local", "instance": self.instance,
                         "checkpoint": str(self.checkpoint), "adapter_sha256": info["adapter_sha256"],
                         "base_model": runtime.MODELS["qwen"]["id"],
                         "base_revision": runtime.MODELS["qwen"]["revision"],
                         "ocr_model": OCR_MODEL, "tutor_model": TUTOR_MODEL,
                         "tutor_uses_ocr_adapter": False, "max_pixels": config["options"]["max_pixels"],
                         "omniedu": omni_identity, "supported_models": self.model_names,
                         "model_loading_policy": "one GPU model at a time"}
        self.activate("qwen")

    def activate(self, name):
        """Called under the request lock. Release the old model before loading the next."""
        if self.active_name == name and self.model is not None:
            return
        if name not in self.checkpoints:
            raise ValueError("OmniEdu 체크포인트가 준비되지 않았습니다.")
        import torch
        self.model = self.processor = None
        self.active_name = None
        self.identity.update(status="switching", active_model=None)
        gc.collect()
        torch.cuda.empty_cache()
        torch.cuda.synchronize()
        print("MODEL_SWITCH", name, "previous model released", flush=True)
        try:
            self.options = self.configs[name]["options"]
            self.model, self.processor, _ = runtime.load_model(name, self.options, self.checkpoints[name], trainable=False)
            self.model.eval()
            self.model.gradient_checkpointing_disable()
            self.active_name = name
            self.identity.update(status="ready", active_model=name, max_pixels=self.options["max_pixels"])
        except Exception:
            self.model = self.processor = None
            self.identity.update(status="load_failed", active_model=None)
            gc.collect()
            torch.cuda.empty_cache()
            raise

    def prepare(self, payload):
        name, limit = validate_request(payload)
        if name not in self.model_names:
            raise ValueError("OmniEdu 체크포인트가 준비되지 않았습니다.")
        messages, images = decode_messages(payload.get("messages"))
        try:
            if name == TUTOR_MODEL and images:
                raise ValueError("현재 튜터 연결은 텍스트 전용입니다.")
            self.activate("omniedu" if name == OMNI_MODEL else "qwen")
            inputs = self.processor.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True,
                return_dict=True, return_tensors="pt", **runtime.template_options(self.active_name))
            inputs.pop("token_type_ids", None)
            if inputs["input_ids"].shape[1] > self.options["max_total_tokens"]:
                raise ValueError("입력 길이가 설정을 초과했습니다. 내용을 임의로 자르지 않습니다.")
            return name, limit, inputs
        finally:
            for image in images:
                image.close()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):
        # No request bodies, photo contents, credentials, or generated text.
        print("HTTP", self.address_string(), format % args, flush=True)

    def json_response(self, status, value):
        raw = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers(); self.wfile.write(raw)

    def authorized(self):
        api_key = self.server.api_key
        if not api_key:
            return True
        authorization = self.headers.get("Authorization", "")
        supplied = authorization[7:] if authorization.startswith("Bearer ") else ""
        if hmac.compare_digest(supplied.encode("utf-8"), api_key.encode("utf-8")):
            return True
        self.json_response(401, {"error": {"message": "Authentication required"}})
        return False

    def do_GET(self):
        if not self.authorized():
            return
        if self.path == "/health":
            self.json_response(200, self.server.inference.identity)
        elif self.path == "/v1/models":
            self.json_response(200, {"object": "list", "data": [
                {"id": name, "object": "model", "owned_by": "local"} for name in self.server.inference.model_names]})
        else:
            self.json_response(404, {"error": {"message": "Unknown endpoint"}})

    def do_POST(self):
        if not self.authorized():
            return
        if self.path != "/v1/chat/completions":
            self.json_response(404, {"error": {"message": "Unknown endpoint"}})
            return
        inference = self.server.inference
        acquired = False
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= MAX_BODY:
                raise ValueError("요청은 42MB 이하의 JSON이어야 합니다.")
            payload = json.loads(self.rfile.read(size))
            validate_request(payload)
            acquired = inference.lock.acquire(timeout=5)
            if not acquired:
                self.json_response(503, {"error": {"message": "모델이 다른 요청을 처리 중입니다. 잠시 후 다시 요청하세요."}})
                return
            name, limit, inputs = inference.prepare(payload)
            self.generate(payload, name, limit, inputs)
        except (ValueError, TypeError, KeyError) as error:
            self.json_response(422, {"error": {"message": str(error)}})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:
            print("REQUEST_FAILED", type(error).__name__, str(error), flush=True)
            if not getattr(self, "stream_started", False):
                self.json_response(500, {"error": {"message": "로컬 모델 요청에 실패했습니다. 서버 로그를 확인하세요."}})
        finally:
            if acquired:
                if hasattr(self.server, "trainer"):
                    self.server.trainer.last_request = time.monotonic()
                inference.lock.release()

    def generate(self, payload, name, limit, inputs):
        import torch
        from transformers import TextIteratorStreamer, StoppingCriteria, StoppingCriteriaList
        inference = self.server.inference
        cancelled = threading.Event()
        started = time.monotonic()
        prefix = inputs["input_ids"].shape[1]
        inputs = inputs.to("cuda:0")
        streamer = TextIteratorStreamer(inference.processor.tokenizer, skip_prompt=True,
                                       skip_special_tokens=True, clean_up_tokenization_spaces=False, timeout=2)
        result = {}

        class Deadline(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):
                return cancelled.is_set() or time.monotonic()-started >= inference.deadline

        def worker():
            manager = inference.model.disable_adapter() if name == TUTOR_MODEL else contextlib.nullcontext()
            try:
                with manager, torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
                    output = inference.model.generate(
                        **inputs, max_new_tokens=limit, do_sample=False, use_cache=True,
                        streamer=streamer, stopping_criteria=StoppingCriteriaList([Deadline()]))
                generated = output[:, prefix:]
                eos = inference.model.generation_config.eos_token_id
                eos = [eos] if isinstance(eos, int) else eos or []
                stop = bool(generated.shape[1] and generated[0, -1].item() in eos)
                result.update(tokens=generated.shape[1], finish="stop" if stop else "timeout" if time.monotonic()-started >= inference.deadline else "length")
            except BaseException as error:
                result["error"] = str(error)
                streamer.end()

        request_id = "chatcmpl-" + uuid.uuid4().hex
        created = int(time.time())
        stream = payload.get("stream", False)
        self.stream_started = stream
        if stream:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True

        def send(value):
            self.wfile.write(("data: " + json.dumps(value, ensure_ascii=False) + "\n\n").encode("utf-8"))
            self.wfile.flush()

        def chunk(delta, finish=None):
            return {"id": request_id, "object": "chat.completion.chunk", "created": created,
                    "model": name, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}

        thread = threading.Thread(target=worker, daemon=True)
        thread.start()
        text = []
        try:
            if stream:
                send(chunk({"role": "assistant"}))
            while True:
                try:
                    piece = next(streamer)
                except queue.Empty:
                    if stream:
                        self.wfile.write(b": generating\n\n"); self.wfile.flush()
                    continue
                except StopIteration:
                    break
                text.append(piece)
                if stream and piece:
                    send(chunk({"content": piece}))
            thread.join()
            if "error" in result:
                if stream:
                    send({"error": {"message": result["error"]}})
                    self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
                else:
                    self.json_response(500, {"error": {"message": result["error"]}})
                return
            usage = {"prompt_tokens": prefix, "completion_tokens": result["tokens"], "total_tokens": prefix+result["tokens"]}
            if stream:
                send(chunk({}, result["finish"]))
                if payload.get("stream_options", {}).get("include_usage"):
                    send({"id": request_id, "object": "chat.completion.chunk", "model": name, "choices": [], "usage": usage})
                self.wfile.write(b"data: [DONE]\n\n"); self.wfile.flush()
            else:
                self.json_response(200, {"id": request_id, "object": "chat.completion", "created": created,
                    "model": name, "choices": [{"index": 0, "message": {"role": "assistant", "content": "".join(text)},
                                                 "finish_reason": result["finish"]}], "usage": usage})
            print("GENERATED", name, "adapter=" + str(name != TUTOR_MODEL), "tokens=" + str(result["tokens"]),
                  "seconds=" + str(round(time.monotonic()-started, 2)), "finish=" + result["finish"], flush=True)
        finally:
            cancelled.set()
            # Do not allow another request to use the model until this worker exits.
            thread.join()
            del inputs


def main(argv=None):
    parser = argparse.ArgumentParser(description="Qwen·OmniEdu 하이브리드 OCR + 기본 튜터 로컬 서버")
    parser.add_argument("--release", action="store_true", help="Require the pinned team OCR checkpoint")
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--enable-omniedu", action="store_true", default=False, help="Explicit legacy OmniEdu experiment")
    parser.add_argument("--omniedu-checkpoint", type=Path)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8091)
    parser.add_argument("--deadline", type=float, default=150)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535 or args.deadline <= 0:
        parser.error("포트와 제한 시간을 확인하세요.")
    api_key = os.getenv("DIDGO_MODEL_SERVER_API_KEY", "").strip()
    try:
        validate_listen_host(args.host, api_key)
    except ValueError as error:
        parser.error(str(error))
    configured_checkpoint = os.getenv("DIDGO_QWEN_CHECKPOINT", "").strip()
    if args.release:
        import sys
        sys.path.insert(0, str(data.ROOT / "backend"))
        from scripts.check_release import CHECKPOINT, LOCK, verify_base, verify_checkpoint
        if args.enable_omniedu:
            parser.error("고정된 OCR 배포에는 기존 이중 모델 자동 학습을 사용할 수 없습니다.")
        checkpoint = args.checkpoint or (Path(configured_checkpoint) if configured_checkpoint else CHECKPOINT)
        verify_checkpoint(data.ROOT / checkpoint)
        if (runtime.MODELS["qwen"]["id"] != LOCK["base_id"]
                or runtime.MODELS["qwen"]["revision"] != LOCK["base_revision"]
                or OCR_MODEL != LOCK["model"] or TUTOR_MODEL != LOCK["runtime"]["DIDGO_TUTOR_MODEL"]):
            parser.error("Qwen 기본 모델 버전이 다릅니다.")
        verify_base(runtime.model_directory("qwen"))
    else:
        checkpoint = args.checkpoint or (Path(configured_checkpoint) if configured_checkpoint else latest_checkpoint())
    checkpoint = (data.ROOT / checkpoint).resolve() if not checkpoint.is_absolute() else checkpoint.resolve()
    config = data.read_json(checkpoint.parent / "run_config.json")
    info, _ = training.checkpoint_info(checkpoint, "qwen", config["manifest_sha256"], require_training=True)
    omni_path, omni = None, None
    if args.enable_omniedu:
        omni_path = active_checkpoint("omniedu") or (args.omniedu_checkpoint.resolve() if args.omniedu_checkpoint else latest_checkpoint("omniedu"))
        omni_config = data.read_json(omni_path.parent / "run_config.json")
        omni_info, _ = training.checkpoint_info(omni_path, "omniedu", omni_config["manifest_sha256"], require_training=True)
        if omni_config.get("shared_manifest_sha256", omni_config["manifest_sha256"]) != config.get("shared_manifest_sha256", config["manifest_sha256"]):
            raise ValueError("두 모델의 검수 데이터 분할이 다릅니다.")
        omni = {"model": OMNI_MODEL, "checkpoint": str(omni_path), "adapter_sha256": omni_info["adapter_sha256"]}
    if args.check_only:
        print(json.dumps({"checkpoint": str(checkpoint), "adapter_sha256": info["adapter_sha256"],
                          "ocr_release": LOCK["release"] if args.release else "unverified",
                          "ocr_model": OCR_MODEL, "tutor_model": TUTOR_MODEL, "omniedu": omni,
                          "model_loaded": False}, ensure_ascii=False, indent=2))
        return
    inference = Inference(checkpoint, deadline=args.deadline, enable_omniedu=args.enable_omniedu,
                          omniedu_checkpoint=omni_path)
    if args.release:
        inference.identity["ocr_release"] = LOCK["release"]
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    server.inference = inference
    server.api_key = api_key
    server.trainer = NeonAutoTrainer(inference)
    # The existing automatic trainer requires BOTH model checkpoints.
    # Keep it available for explicit legacy hybrid serving, not crop-only OCR.
    if args.enable_omniedu:
        server.trainer.start()
    else:
        print("AUTO_TRAIN_DISABLED: legacy dual-model trainer requires --enable-omniedu", flush=True)
    print(json.dumps({**inference.identity, "url": f"http://{args.host}:{args.port}/v1"}, ensure_ascii=False), flush=True)
    try:
        server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.trainer.stop()
        server.server_close()


if __name__ == "__main__":
    main()
