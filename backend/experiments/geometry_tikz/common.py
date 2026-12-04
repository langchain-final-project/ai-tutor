"""Model-specific loading and target masking for the geometry pilot."""

import os
import sys
import json
import re
import types
import importlib
import hashlib
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("USE_FLAX", "0")
ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / ".venv/geometry-reconstruction"
DATA = ROOT / "data/finetune/experiments/geometry_tikz_v1"
os.environ.setdefault("HF_MODULES_CACHE", str(BASE / "hf_modules"))
PROMPT = (
    "<image>\nPlease generate the corresponding TikZ code that accurately represents "
    "the visual elements in the image. TikZ is a powerful tool for creating vector "
    "graphics within LaTeX documents. Your generated code should be precise, "
    "well-structured, and should recreate the image as faithfully as possible."
)
SPECS = {
    "detikzify": {
        "model_id": "nllg/detikzify-ds-1.3b",
        "revision": "829f275d67f9352237251c1862bb6e7a3202671b",
        "local": "detikzify-ds-1.3b",
        "image_size": 384,
        "image_tokens": 364,
        "target_modules": r"model\.layers\.\d+\.self_attn\.(q_proj|v_proj)",
        "expected_modules": 48,
        "quantization": "none_bf16_frozen_base",
    },
    "geotikzbridge": {
        "model_id": "SJY-1995/GeoTikzBridge-Base-8B",
        "revision": "e2f9e491ab7a2579123afe0c55383faaa8bd133c",
        "local": "GeoTikzBridge-Base-8B",
        "image_size": 448,
        "image_tokens": 256,
        "target_modules": r"language_model\.model\.layers\.\d+\.attention\.(wqkv|wo)",
        "expected_modules": 64,
        "quantization": "nf4_double_quant_bf16_compute",
    },
}


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def check_environment():
    import importlib.metadata as metadata
    expected = {
        "torch": "2.7.1+cu128", "torchvision": "0.22.1+cu128",
        "transformers": "4.37.2", "accelerate": "0.27.2",
        "timm": "1.0.11", "peft": "0.9.0", "bitsandbytes": "0.50.2",
    }
    actual = {key: metadata.version(key) for key in expected}
    wrong = {key: (actual[key], val) for key, val in expected.items() if actual[key] != val}
    if wrong:
        raise RuntimeError(f"Use .venv/geometry-reconstruction/envs/modern. Version mismatch: {wrong}")
    return actual


def legacy_module():
    name = "geometry_detikzify_v1"
    if name not in sys.modules:
        package = types.ModuleType(name)
        package.__path__ = [str(BASE / "sources/DeTikZify/detikzify/model/v1")]
        sys.modules[name] = package
    return importlib.import_module(name + ".modeling_detikzify")


def conversation_module():
    name = "geometry_internvl"
    if name not in sys.modules:
        package = types.ModuleType(name)
        package.__path__ = [str(BASE / "models/GeoTikzBridge-Base-8B")]
        sys.modules[name] = package
    return importlib.import_module(name + ".conversation")


def tokenizer_for(model_name):
    from transformers import AutoTokenizer
    if model_name == "detikzify":
        tokenizer = AutoTokenizer.from_pretrained(
            "deepseek-ai/deepseek-coder-1.3b-base", local_files_only=True,
            model_max_length=2048, add_bos_token=False, add_eos_token=False,
            pad_token="<pad>", legacy=False,
        )
        if tokenizer.bos_token_id != 32013:
            raise ValueError("DeTikZify image-token vocabulary mismatch")
    else:
        tokenizer = AutoTokenizer.from_pretrained(
            str(BASE / "models" / SPECS[model_name]["local"]),
            local_files_only=True, trust_remote_code=True, use_fast=False,
        )
    return tokenizer


def tokenizer_fingerprint(tokenizer):
    payload = {"vocabulary": tokenizer.get_vocab(), "special_tokens": tokenizer.special_tokens_map,
               "add_bos_token": getattr(tokenizer, "add_bos_token", None),
               "add_eos_token": getattr(tokenizer, "add_eos_token", None)}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def encode_example(model_name, tokenizer, code, max_length=2048):
    import torch
    spec = SPECS[model_name]
    if model_name == "detikzify":
        prefix = [32013] * spec["image_tokens"]
        eos = 32014
    else:
        config = json.loads((BASE / "models" / spec["local"] / "config.json").read_text())
        conv = conversation_module().get_conv_template(config["template"])
        question = PROMPT.replace("<image>", "<img>" + "<IMG_CONTEXT>" * spec["image_tokens"] + "</img>")
        conv.append_message(conv.roles[0], question)
        conv.append_message(conv.roles[1], None)
        prefix = tokenizer(conv.get_prompt(), add_special_tokens=True)["input_ids"]
        eos = tokenizer.convert_tokens_to_ids(conv.sep.strip())
        image_id = tokenizer.convert_tokens_to_ids("<IMG_CONTEXT>")
        if prefix.count(image_id) != spec["image_tokens"]:
            raise ValueError("GeoTikzBridge visual placeholder count mismatch")
    target = tokenizer(code, add_special_tokens=False)["input_ids"] + [eos]
    if len(prefix) + len(target) > max_length:
        raise ValueError(f"Target would be truncated: {len(prefix) + len(target)} > {max_length}")
    if tokenizer.decode(target[:-1], skip_special_tokens=False) != code:
        # SentencePiece can normalize a leading/trailing newline. No content may be lost.
        decoded = tokenizer.decode(target[:-1], skip_special_tokens=False)
        if decoded.strip() != code.strip():
            raise ValueError("Tokenizer target round-trip changed the drawing code")
    ids = torch.tensor([prefix + target], dtype=torch.long)
    labels = torch.tensor([[-100] * len(prefix) + target], dtype=torch.long)
    assert (labels[:, :len(prefix)] == -100).all()
    assert int((labels != -100).sum()) == len(target)
    return {"input_ids": ids, "attention_mask": torch.ones_like(ids), "labels": labels,
            "prefix_length": len(prefix), "target_length": len(target), "eos_token_id": eos}


def preprocess(model_name, image):
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(image).convert("RGB")
    size = SPECS[model_name]["image_size"]
    image = ImageOps.pad(image, (size, size), color="white", method=Image.Resampling.LANCZOS)
    if model_name == "detikzify":
        processor = legacy_module().DetikzifyImageProcessor.from_pretrained(
            "vit_so400m_patch14_siglip_384.webli")
        return processor(images=image, return_tensors="pt")["pixel_values"]
    from torchvision import transforms as T
    transform = T.Compose([T.ToTensor(), T.Normalize((0.485, 0.456, 0.406), (0.229, 0.224, 0.225))])
    return transform(image).unsqueeze(0)


@dataclass
class Bundle:
    model_name: str
    base: object
    tokenizer: object
    vision: object = None
    adapter: object = None


def load_base(model_name, *, meta=False):
    import torch
    from accelerate import init_empty_weights
    from transformers import AutoConfig, AutoModel, BitsAndBytesConfig
    spec = SPECS[model_name]
    path = BASE / "models" / spec["local"]
    tokenizer = tokenizer_for(model_name)
    if not meta:
        if not torch.cuda.is_available():
            raise RuntimeError("A CUDA GPU is required for this pilot")
        if not torch.cuda.is_bf16_supported():
            raise RuntimeError("This configuration requires native BF16 support; choose another explicit configuration")
        free, total = torch.cuda.mem_get_info()
        if free < 5.8 * 1024**3:
            raise RuntimeError(f"Only {free / 1024**3:.2f} GiB GPU memory free. Stop the OCR server first.")
    if model_name == "detikzify":
        module = legacy_module()
        config = module.DetikzifyConfig.from_pretrained(str(path), local_files_only=True)
        if meta:
            with init_empty_weights():
                base = module.DetikzifyForCausalLM(config)
            return Bundle(model_name, base, tokenizer)
        base = module.DetikzifyForCausalLM.from_pretrained(
            str(path), torch_dtype=torch.bfloat16, low_cpu_mem_usage=True,
            local_files_only=True).eval().cuda()
        import timm
        vision = timm.create_model(
            "vit_so400m_patch14_siglip_384.webli", pretrained=True,
            pretrained_cfg_overlay={"file": str(BASE / "models/siglip/open_clip_model.safetensors"), "hf_hub_id": None})
        vision = vision.eval().requires_grad_(False).to(device="cuda", dtype=torch.bfloat16)
        base.model.vision_model = module.DetikzifyVisionModel(vision)
        return Bundle(model_name, base, tokenizer, vision)
    config = AutoConfig.from_pretrained(str(path), trust_remote_code=True, local_files_only=True)
    if meta:
        with init_empty_weights():
            base = AutoModel.from_config(config, trust_remote_code=True, use_flash_attn=False)
        return Bundle(model_name, base, tokenizer)
    quant = BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16, llm_int8_skip_modules=["vision_model", "mlp1"])
    base = AutoModel.from_pretrained(
        str(path), trust_remote_code=True, local_files_only=True, use_flash_attn=False,
        torch_dtype=torch.bfloat16, low_cpu_mem_usage=True,
        quantization_config=quant, device_map={"": "cuda:0"}).eval()
    base.img_context_token_id = tokenizer.convert_tokens_to_ids("<IMG_CONTEXT>")
    return Bundle(model_name, base, tokenizer, base.vision_model)


def attach_lora(bundle, *, meta=False, checkpoint=None, trainable=True):
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    spec = SPECS[bundle.model_name]
    matches = [name for name, _ in bundle.base.named_modules() if re.fullmatch(spec["target_modules"], name)]
    if len(matches) != spec["expected_modules"]:
        raise ValueError(f"Unexpected LoRA targets: {len(matches)} rather than {spec['expected_modules']}")
    bundle.base.requires_grad_(False)
    if bundle.vision is not None:
        bundle.vision.requires_grad_(False)
    if checkpoint is not None:
        adapter = PeftModel.from_pretrained(bundle.base, str(checkpoint), is_trainable=trainable)
    else:
        config = LoraConfig(r=8, lora_alpha=16, lora_dropout=0.05, bias="none",
                            target_modules=spec["target_modules"], task_type=None)
        if meta:
            with torch.device("meta"):
                adapter = get_peft_model(bundle.base, config)
        else:
            adapter = get_peft_model(bundle.base, config)
    for name, param in adapter.named_parameters():
        if param.requires_grad:
            if "lora_" not in name:
                raise ValueError(f"Unexpected trainable base parameter: {name}")
            if not meta:
                param.data = param.data.float()
    bundle.adapter = adapter
    return {"target_module_count": len(matches), "target_modules": matches,
            "trainable_parameters": sum(p.numel() for p in adapter.parameters() if p.requires_grad)}


def visual_features(bundle, image_path):
    import torch
    from PIL import Image
    pixels = preprocess(bundle.model_name, Image.open(image_path)).to("cuda", dtype=torch.bfloat16)
    with torch.no_grad():
        if bundle.model_name == "detikzify":
            features = bundle.base.model.mm_projector(bundle.base.model.get_vision_features(pixels))
        else:
            features = bundle.base.extract_feature(pixels)
    return features.detach().cpu()


def offload_frozen_visual_modules(bundle):
    import torch
    # Visual features are fixed because neither the encoder nor projector is trained.
    if bundle.model_name == "detikzify":
        bundle.vision.to("cpu")
        bundle.base.model.mm_projector.to("cpu")
    else:
        bundle.base.vision_model.to("cpu")
        bundle.base.mlp1.to("cpu")
    torch.cuda.empty_cache()


def forward_cached(bundle, encoded, features):
    import torch
    base = bundle.base
    if bundle.model_name == "detikzify":
        lm = base
        image_id = 32013
    else:
        lm = base.language_model
        image_id = base.img_context_token_id
    # The root's first parameter may be an offloaded CPU vision parameter.
    device = next(lm.parameters()).device
    ids = encoded["input_ids"].to(device)
    with torch.no_grad():
        embeds = lm.get_input_embeddings()(ids).detach().clone()
        selected = ids == image_id
        fixed = features.to(device, dtype=embeds.dtype).reshape(-1, embeds.shape[-1])
        if int(selected.sum()) != len(fixed):
            raise ValueError("Cached feature count differs from visual placeholder count")
        embeds[selected] = fixed
    # Makes checkpointed activations differentiable without training the frozen embeddings.
    embeds.requires_grad_(True)
    kwargs = dict(input_ids=ids, inputs_embeds=embeds) if bundle.model_name == "detikzify" else dict(inputs_embeds=embeds)
    return lm(**kwargs, attention_mask=encoded["attention_mask"].to(device),
              labels=encoded["labels"].to(device), use_cache=False, return_dict=True)


def read_manifest(path=None):
    path = Path(path or DATA / "manifest.json")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for row in manifest["samples"]:
        for key in ("image", "label"):
            target = ROOT / row[key]
            if not target.is_file() or sha256(target) != row[key + "_sha256"]:
                raise ValueError(f"Missing or changed {key}: {target}. Re-run preparation and review.")
    groups = {}
    for row in manifest["samples"]:
        old = groups.setdefault(row["group_id"], row["split"])
        if old != row["split"]:
            raise ValueError(f"Group leakage: {row['group_id']}")
        if row["id"].startswith("basic_") and row["split"] != "test":
            raise ValueError("Unit 05 must remain final-test-only")
    return manifest
