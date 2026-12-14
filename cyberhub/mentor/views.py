from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST

from core.ai.client import OllamaError
from core.markdown import render_markdown

from . import services
from .forms import ConversationTitleForm, QuestionForm
from .models import Conversation, Message


@login_required
@require_http_methods(["GET", "POST"])
def chat(request, conversation_id=None):
    conversations = Conversation.objects.filter(user=request.user)
    conversation = None
    if conversation_id is not None:
        conversation = get_object_or_404(conversations, pk=conversation_id)

    form = QuestionForm(request.POST if request.method == "POST" else None, user=request.user)
    error = None
    if request.method == "POST":
        wants_json = request.headers.get("Accept") == "application/json"
        if form.is_valid():
            question = form.cleaned_data["question"]
            try:
                reply = services.get_reply(
                    request.user, conversation, question,
                    source_notes=[
                        {"title": note.title, "content": note.content}
                        for note in form.cleaned_data["source_notes"]
                    ],
                )
                conversation, badge_slug = services.save_exchange(
                    request.user, conversation, question, reply.text,
                    include_in_context=reply.include_in_context, badge_command=reply.badge_command,
                )
            except OllamaError as exc:
                error, status = str(exc), 503
            except services.ConversationChanged:
                error = "This chat changed in another tab. Refresh it before sending another message."
                status = 409
            else:
                url = reverse("mentor:conversation", args=[conversation.pk])
                if wants_json:
                    data = {
                        "reply_html": render_markdown(reply.text),
                        "conversation_url": url,
                        "conversation_title": conversation.title,
                        "rename_url": reverse("mentor:rename_conversation", args=[conversation.pk]),
                        "delete_url": reverse("mentor:delete_conversation", args=[conversation.pk]),
                    }
                    if badge_slug:
                        data["notification_url"] = reverse("badges:pending_notification", kwargs={"slug": badge_slug})
                    return JsonResponse(data)
                return redirect(url)

        elif wants_json or "question" not in form.errors:
            error = next(iter(form.errors.values()))[0]
            status = 422

        if wants_json:
            return JsonResponse({"error": error}, status=status)

    transcript = []
    if conversation is not None:
        for message in conversation.messages.all():
            content = (
                render_markdown(message.content)
                if message.role == Message.Role.ASSISTANT else message.content
            )
            transcript.append({"role": message.role, "content": content})

    return render(request, "mentor/chat.html", {
        "form": form,
        "error": error,
        "transcript": transcript,
        "conversation": conversation,
        "conversations": conversations,
        "title_form": ConversationTitleForm(),
    })


@login_required
@require_POST
def rename_conversation(request, conversation_id):
    conversations = Conversation.objects.filter(user=request.user, pk=conversation_id)
    get_object_or_404(conversations)
    form = ConversationTitleForm(request.POST)
    wants_json = request.headers.get("Accept") == "application/json"
    if not form.is_valid():
        error = form.errors["title"][0]
        if wants_json:
            return JsonResponse({"error": error}, status=400)
        return HttpResponseBadRequest(error, content_type="text/plain")

    # Update only the title so an in-flight reply keeps its history and revision.
    title = form.cleaned_data["title"]
    if not conversations.update(title=title):
        raise Http404
    if wants_json:
        return JsonResponse({"title": title})
    return redirect("mentor:conversation", conversation_id=conversation_id)


@login_required
@require_POST
def delete_conversation(request, conversation_id):
    conversation = get_object_or_404(Conversation, user=request.user, pk=conversation_id)
    conversation.delete()
    if request.headers.get("Accept") == "application/json":
        return HttpResponse(status=204)
    return redirect("mentor:chat")
