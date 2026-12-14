from django.core.management.base import BaseCommand, CommandError
from aa_voice.audio import Cache, AudioError
from aa_voice.config import config
from aa_voice.sayings import SAYINGS


class Command(BaseCommand):
    help = "Pre-generate permanent voice sayings; safely rerun to resume."

    def add_arguments(self, parser):
        parser.add_argument("--category", choices=list(SAYINGS))

    def handle(self, *args, **options):
        cache = Cache(config())
        categories = [options['category']] if options['category'] else SAYINGS
        failed = 0
        for category in categories:
            for i, text in enumerate(SAYINGS[category], 1):
                try:
                    _, hit = cache.get(text, permanent=True)
                    self.stdout.write(f"{category}/{i}: {'cached' if hit else 'generated'}")
                except (AudioError, OSError) as exc:
                    failed += 1
                    self.stderr.write(f"{category}/{i}: {exc}")
        if failed:
            raise CommandError(f"{failed} sayings failed; rerun to retry")
