"""python manage.py ai_reindex [--source job|handbook|policy|learning|faq] [--keyword-only]

(Re)builds HIRA's searchable knowledge: chunks every source with its access label, drops chunks whose
source is gone, and adds embeddings for new or changed chunks when embeddings are switched on (admin, AI
settings). Safe to run any time.
"""

from django.core.management.base import BaseCommand

from ai.retrieval import reindex


class Command(BaseCommand):
    help = "Rebuild HIRA's knowledge index (chunks, access labels, embeddings)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source", choices=["job", "company", "handbook", "policy", "learning", "faq"], default=None
        )
        parser.add_argument("--keyword-only", action="store_true", help="Text only; no embedding calls")

    def handle(self, *args, **options):
        from hr import handbook

        if options["source"] in (None, "", "handbook"):
            handbook.sync()  # the structured handbook text first (Prompt 10)
        result = reindex(source=options["source"], embed=not options["keyword_only"])
        self.stdout.write(
            f"Chunks created {result['created']}, updated {result['updated']}, removed {result['removed']}, "
            f"embedded {result['embedded']}."
        )
