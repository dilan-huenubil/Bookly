"""Señales para notificar por correo los cambios de estado de los pedidos."""
from django.db import transaction
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Order


@receiver(pre_save, sender=Order)
def remember_previous_tracking_status(sender, instance, **kwargs):
    if not instance.pk:
        instance._previous_tracking_status = None
        return
    instance._previous_tracking_status = (
        Order.objects.filter(pk=instance.pk).values_list('tracking_status', flat=True).first()
    )


@receiver(post_save, sender=Order)
def notify_tracking_status_change(sender, instance, created, **kwargs):
    if created or kwargs.get('raw'):
        return
    previous = getattr(instance, '_previous_tracking_status', None)
    if previous is None or previous == instance.tracking_status:
        return
    # Solo se notifican pedidos pagados (los no pagados no tienen seguimiento real).
    if instance.status != 'paid':
        return

    from .emails import safe_send_order_status_email

    order_id = instance.pk
    base_url = getattr(instance, '_email_base_url', None)
    transaction.on_commit(lambda: safe_send_order_status_email(order_id, base_url=base_url))
