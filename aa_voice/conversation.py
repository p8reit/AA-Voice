"""Exact matching only. No transcript collection or automatic learning."""
import hashlib
import unicodedata

from aa_voice.audio import MAX_TEXT


def clean(text):
    text = text.strip()
    if not 1 <= len(text) <= MAX_TEXT:
        raise ValueError(f"Use 1–{MAX_TEXT} characters.")
    return text


def question_key(text):
    text = unicodedata.normalize("NFKC", clean(text)).casefold()
    text = " ".join(text.split()).rstrip("?.!").strip()
    if not text:
        raise ValueError("Enter a question.")
    return hashlib.sha256(text.encode()).hexdigest()


def teach(guild_id, question, response):
    from .models import VoiceResponse

    question, response = clean(question), clean(response)
    key = question_key(question)
    return VoiceResponse.objects.get_or_create(
        guild_id=guild_id,
        question_key=key,
        response_key=hashlib.sha256(response.encode()).hexdigest(),
        defaults={"question": question, "response": response},
    )[1]


def lookup(guild_id, question):
    from .models import VoiceResponse

    return list(VoiceResponse.objects.filter(
        guild_id=guild_id, question_key=question_key(question),
    ).order_by("selections", "pk").values_list("pk", "response")[:20])


def selected(guild_id, pk):
    from django.db.models import F
    from .models import VoiceResponse

    VoiceResponse.objects.filter(guild_id=guild_id, pk=pk).update(
        selections=F("selections") + 1,
    )


def forget(guild_id, question):
    from .models import VoiceResponse

    return VoiceResponse.objects.filter(
        guild_id=guild_id, question_key=question_key(question),
    ).delete()[0]
