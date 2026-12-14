from django import template

from progress import services as progress_services

register = template.Library()


@register.simple_tag
def get_badge_notifications(user):
    unseen = progress_services.get_badge_notifications(user) if user.is_authenticated else ()
    return {
        "unseen": unseen,
        "pending": [item for item in unseen if item.pending],
        "unread_count": sum(not item.pending for item in unseen),
    }
