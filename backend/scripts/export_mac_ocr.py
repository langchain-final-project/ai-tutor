"""Build the pinned OCR GGUF offline. Original model and active preset stay untouched."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_release import ARTIFACTS, CHECKPOINT, LOCK, RELEASE, verify, verify_base, verify_checkpoint


def merge(base, adapter, output):
    import torch
    from peft import PeftModel, get_peft_model_state_dict
    from safetensors.torch import load_file
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

    torch.set_num_threads(6)
    model = Qwen3VLForConditionalGeneration.from_pretrained(
        base, local_files_only=True, dtype=torch.bfloat16, device_map={'': 'cpu'})
    attached = PeftModel.from_pretrained(model, adapter, local_files_only=True)
    reference = load_file(adapter / 'adapter_model.safetensors', device='cpu')
    loaded = get_peft_model_state_dict(attached)
    if not reference or reference.keys() != loaded.keys() or any(
            not torch.equal(loaded[k].detach().to(t.dtype), t) for k, t in reference.items()):
        raise ValueError('추가 학습 텐서가 원본과 다릅니다.')
    merged = attached.merge_and_unload(safe_merge=True)
    merged.save_pretrained(output, safe_serialization=True, max_shard_size='4GB')
    AutoProcessor.from_pretrained(base, local_files_only=True).save_pretrained(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', required=True, type=Path)
    parser.add_argument('--checkpoint', type=Path, default=CHECKPOINT)
    parser.add_argument('--converter', type=Path, required=True, help='llama.cpp convert_hf_to_gguf.py')
    parser.add_argument('--output', type=Path, default=ARTIFACTS / 'model-q8.gguf')
    args = parser.parse_args()
    if args.output.exists():
        verify(args.output, 'mac_q8_sha256')
        print(RELEASE, 'existing GGUF verified')
        return
    verify(args.converter, 'mac_converter_sha256')
    verify_checkpoint(args.checkpoint)
    verify_base(args.base)
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.output.parent) as temp:
        merged = Path(temp) / 'hf-merged'
        gguf = Path(temp) / 'review12.gguf'
        merge(args.base.resolve(), args.checkpoint.resolve(), merged)
        subprocess.run([sys.executable, '-B', str(args.converter), str(merged),
                        '--model-name', LOCK['mac_conversion_name'], '--outtype', 'q8_0',
                        '--outfile', str(gguf)], check=True)
        verify(gguf, 'mac_q8_sha256')
        # Atomic, same filesystem, no overwrite if another export completed.
        os.link(gguf, args.output)
    print(RELEASE, 'export verified', LOCK['mac_q8_sha256'])


if __name__ == '__main__':
    main()
