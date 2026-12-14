"""Run one variant per disposable Chatterbox GPU process, never in the live server."""
import argparse
import contextlib
import importlib.metadata
import inspect
import json
import statistics
import time
from pathlib import Path

CASES = {
    'short': 'Jump! Jump! Jump!',
    'medium': 'Everybody get in fleet and warp to the gate.',
    'long': 'Okay lads! Hostiles are coming through the gate. Anchor up, follow your fleet commander, and get ready to engage.',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', required=True, type=Path)
    parser.add_argument('--model', choices=('original', 'turbo'), default='original')
    parser.add_argument('--precision', choices=('native', 'fp32', 'tf32', 'fp16', 'bf16'), default='native')
    parser.add_argument('--cache-conditioning', action='store_true')
    parser.add_argument('--attempts', type=int, choices=range(1, 11), default=3)
    parser.add_argument('--save-dir', type=Path)
    args = parser.parse_args()
    if not args.reference.is_file():
        parser.error('Reference WAV does not exist')

    import torch
    from server import _validate_audio, encode_wav

    version = importlib.metadata.version('chatterbox-tts')
    if version != '0.1.6' or not torch.__version__.startswith('2.6.0'):
        raise RuntimeError('Qualification targets Chatterbox 0.1.6 and PyTorch 2.6.0')
    if not torch.cuda.is_available():
        raise RuntimeError('CUDA is required; no CPU fallback')
    if args.precision == 'bf16' and not torch.cuda.is_bf16_supported():
        raise RuntimeError('BF16 is not supported by this runtime')
    if args.precision != 'native':
        tf32 = args.precision == 'tf32'
        torch.backends.cuda.matmul.allow_tf32 = tf32
        torch.backends.cudnn.allow_tf32 = tf32
    if args.model == 'turbo':
        from chatterbox.tts_turbo import ChatterboxTurboTTS as Model
    else:
        from chatterbox.tts import ChatterboxTTS as Model

    def emit(**record):
        print(json.dumps(record), flush=True)

    def amp():
        dtype = {'fp16': torch.float16, 'bf16': torch.bfloat16}.get(args.precision)
        return torch.autocast('cuda', dtype=dtype) if dtype else contextlib.nullcontext()

    start = time.perf_counter()
    model = Model.from_pretrained(device='cuda')
    torch.cuda.synchronize()
    emit(event='model_loaded', model=args.model, precision=args.precision, cached=args.cache_conditioning,
         torch=torch.__version__, chatterbox=version, gpu=torch.cuda.get_device_name(0),
         load_seconds=round(time.perf_counter() - start, 4),
         matmul_tf32=torch.backends.cuda.matmul.allow_tf32,
         cudnn_tf32=torch.backends.cudnn.allow_tf32,
         allocated_mib=round(torch.cuda.memory_allocated() / 1048576, 1),
         reserved_mib=round(torch.cuda.memory_reserved() / 1048576, 1))
    params = inspect.signature(model.generate).parameters
    if 'audio_prompt_path' not in params:
        raise RuntimeError('Unsupported model.generate signature')
    exaggeration = 0.0 if args.model == 'turbo' else 0.5
    opts = {'audio_prompt_path': str(args.reference), 'temperature': 0.8,
            'exaggeration': exaggeration, 'cfg_weight': 0.0 if args.model == 'turbo' else 0.5}
    opts = {key: value for key, value in opts.items() if key in params}
    if args.cache_conditioning:
        prepare = model.prepare_conditionals
        kw = {'exaggeration': exaggeration} if 'exaggeration' in inspect.signature(prepare).parameters else {}
        start = time.perf_counter()
        with torch.inference_mode():
            prepare(str(args.reference), **kw)
        torch.cuda.synchronize()
        if getattr(model, 'conds', None) is None:
            raise RuntimeError('Conditioning was not retained')
        emit(event='conditioning_prepared', seconds=round(time.perf_counter() - start, 4))
        opts['audio_prompt_path'] = None

    if args.save_dir:
        args.save_dir.mkdir(parents=True, exist_ok=True)

    def render(text, seed):
        torch.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        start = time.perf_counter()
        with torch.inference_mode(), amp():
            wav = model.generate(text, **opts)
        torch.cuda.synchronize()
        generated = time.perf_counter()
        metrics = _validate_audio(wav, model.sr, max_seconds=60.0)
        data = encode_wav(wav.float(), model.sr, 1.0)
        end = time.perf_counter()
        elapsed = end - start
        return data, {'generation_seconds': round(generated - start, 5),
                      'validation_encode_seconds': round(end - generated, 5),
                      'seconds': round(elapsed, 5), 'audio_seconds': metrics['duration_seconds'],
                      'rtf': round(elapsed / metrics['duration_seconds'], 5),
                      'peak_allocated_mib': round(torch.cuda.max_memory_allocated() / 1048576, 1),
                      'peak_reserved_mib': round(torch.cuda.max_memory_reserved() / 1048576, 1)}

    render(CASES['short'], 1000)  # warmup excluded from measured trials
    for case, text in CASES.items():
        samples = []
        for attempt in range(1, args.attempts + 1):
            data, sample = render(text, 1000 + attempt)
            samples.append(sample)
            emit(event='trial', case=case, attempt=attempt, **sample)
            if args.save_dir:
                name = f'{args.model}-{args.precision}-{int(args.cache_conditioning)}-{case}-{attempt}.wav'
                (args.save_dir / name).write_bytes(data)
        emit(event='summary', case=case, median={key: round(statistics.median(s[key] for s in samples), 5)
                                                  for key in samples[0]})


if __name__ == '__main__':
    main()
