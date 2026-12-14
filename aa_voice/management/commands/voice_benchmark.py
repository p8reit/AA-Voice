import json

from django.core.management.base import BaseCommand, CommandError

from aa_voice.benchmark import CASES, measure, summarize
from aa_voice.config import config


class Command(BaseCommand):
    help = 'Measure uncached speech API latency without changing cached announcements.'

    def add_arguments(self, parser):
        parser.add_argument('--attempts', type=int, default=3, choices=range(1, 11))

    def handle(self, *args, **options):
        cfg = config()
        self.stdout.write(json.dumps({'voice': cfg.voice, 'revision': cfg.revision,
                                      'attempts': options['attempts']}))
        failed = 0
        for name, text in CASES.items():
            samples = []
            for attempt in range(1, options['attempts'] + 1):
                try:
                    sample = measure(cfg, text)
                except Exception as exc:
                    failed += 1
                    self.stderr.write(json.dumps({'case': name, 'attempt': attempt,
                                                   'error': type(exc).__name__}))
                    continue
                samples.append(sample)
                self.stdout.write(json.dumps({'case': name, 'attempt': attempt, **sample}))
            if samples:
                self.stdout.write(json.dumps({'case': name, 'successful': len(samples),
                                              'median': summarize(samples)}))
        if failed:
            raise CommandError(f'{failed} benchmark requests failed')
