"""Correos transaccionales de pedidos (boleta y estado de seguimiento)."""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils import timezone

from .models import Order
from .receipts import build_receipt_pdf

logger = logging.getLogger(__name__)

# Orden de los estados de seguimiento, usado para la barra de progreso del correo.
TRACKING_STEPS = [key for key, _ in Order.TRACKING_CHOICES]

TRACKING_MESSAGES = {
    'solicitud_compra': 'Recibimos tu solicitud de compra y tu pago fue confirmado. Pronto revisaremos tus productos.',
    'confirmacion_productos': 'Confirmamos la disponibilidad de los productos de tu pedido.',
    'preparando': 'Estamos preparando tu pedido con mucho cuidado.',
    'en_camino': '¡Tu pedido va en camino a la dirección de despacho!',
    'entregado': 'Tu pedido fue entregado. ¡Esperamos que disfrutes tu lectura!',
}


def format_clp(value):
    try:
        return f"{int(value or 0):,}".replace(',', '.')
    except (TypeError, ValueError):
        return str(value)


def _buyer_name(order):
    full_name = ''
    try:
        full_name = (order.user.get_full_name() or '').strip()
    except Exception:
        pass
    return order.shipping_name or full_name or getattr(order.user, 'username', '') or order.email


def get_request_base_url(request):
    """Construye la URL base desde el request actual (como PasswordResetView), con respaldo en SITE_BASE_URL."""
    if request is None:
        return settings.SITE_BASE_URL
    protocol = 'https' if (request.is_secure() or settings.IS_PRODUCTION) else request.scheme
    return f"{protocol}://{request.get_host()}".rstrip('/')


def order_email_context(order, base_url=None):
    items = []
    subtotal = 0
    for item in order.items.select_related('book').all():
        line_total = item.quantity * item.price_at_purchase
        subtotal += line_total
        items.append({
            'sku': item.book.sku,
            'title': item.book.title,
            'quantity': item.quantity,
            'unit_price': format_clp(item.price_at_purchase),
            'line_total': format_clp(line_total),
        })

    current_index = TRACKING_STEPS.index(order.tracking_status) if order.tracking_status in TRACKING_STEPS else 0
    steps = [
        {
            'label': label,
            'done': index <= current_index,
            'current': index == current_index,
        }
        for index, (_, label) in enumerate(Order.TRACKING_CHOICES)
    ]

    resolved_base_url = (base_url or settings.SITE_BASE_URL).rstrip('/')

    estimated_delivery_display = (
        order.estimated_delivery_date.strftime('%d/%m/%Y')
        if order.estimated_delivery_date
        else 'Por confirmar'
    )

    tracking_label = order.get_tracking_status_display()
    if order.tracking_status == 'entregado':
        status_headline = 'Tu pedido fue entregado'
        status_subject = f'Tu pedido {order.commerce_order} fue entregado'
    else:
        status_headline = f'Tu pedido está en estado {tracking_label}'
        status_subject = f'Tu pedido {order.commerce_order} está en estado {tracking_label}'

    return {
        'order': order,
        'buyer_name': _buyer_name(order),
        'order_date': timezone.localtime(order.created_at) if order.created_at else timezone.localtime(),
        'items': items,
        'subtotal': format_clp(subtotal),
        'amount': format_clp(order.amount),
        'estimated_delivery_display': estimated_delivery_display,
        'tracking_label': tracking_label,
        'status_headline': status_headline,
        'status_subject': status_subject,
        'tracking_message': TRACKING_MESSAGES.get(order.tracking_status, ''),
        'steps': steps,
        'mis_pedidos_url': f"{resolved_base_url}/mis_pedidos/",
        'site_url': resolved_base_url,
    }


def _send(subject, template_base, context, to_email, attachments=None, tags=None):
    """Envía el correo a través de Brevo (backend Anymail configurado en settings.EMAIL_BACKEND)."""
    text_body = render_to_string(f'core/emails/{template_base}.txt', context)
    html_body = render_to_string(f'core/emails/{template_base}.html', context)
    email = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[to_email],
    )
    email.attach_alternative(html_body, 'text/html')
    for filename, content, mimetype in attachments or []:
        email.attach(filename, content, mimetype)
    # Etiquetas de Brevo (Anymail): permiten filtrar estos envíos en el panel de Brevo.
    email.tags = ['bookly', 'pedido'] + list(tags or [])
    email.metadata = {'commerce_order': context['order'].commerce_order}
    email.send(fail_silently=False)

    status = getattr(email, 'anymail_status', None)
    if status is not None:
        logger.info('Brevo envió "%s" a %s (message_id=%s, status=%s)',
                    subject, to_email, status.message_id, status.status)


def send_order_receipt_email(order, base_url=None):
    """Envía la boleta de la compra: resumen en el cuerpo y PDF adjunto."""
    context = order_email_context(order, base_url=base_url)
    pdf_bytes = build_receipt_pdf(context)
    _send(
        subject=f'Tu boleta de compra Bookly - Orden {order.commerce_order}',
        template_base='order_receipt_email',
        context=context,
        to_email=order.email,
        attachments=[(f'boleta-{order.commerce_order}.pdf', pdf_bytes, 'application/pdf')],
        tags=['boleta'],
    )


def send_order_status_email(order, base_url=None):
    """Envía el estado de seguimiento actual del pedido."""
    context = order_email_context(order, base_url=base_url)
    _send(
        subject=context['status_subject'],
        template_base='order_status_email',
        context=context,
        to_email=order.email,
        tags=['estado-pedido', order.tracking_status],
    )


def send_order_confirmation_emails(order_id, base_url=None):
    """Envía la boleta y el estado inicial una sola vez por pedido pagado.

    Se puede llamar desde flow_return y flow_callback sin duplicar correos:
    la marca ``confirmation_emails_sent`` se actualiza de forma atómica.
    """
    claimed = Order.objects.filter(
        pk=order_id,
        status='paid',
        confirmation_emails_sent=False,
    ).update(confirmation_emails_sent=True)
    if not claimed:
        return False

    order = Order.objects.select_related('user').get(pk=order_id)
    if not order.email:
        return False

    try:
        send_order_receipt_email(order, base_url=base_url)
    except Exception:
        logger.exception('No se pudo enviar la boleta del pedido %s', order.commerce_order)
    try:
        send_order_status_email(order, base_url=base_url)
    except Exception:
        logger.exception('No se pudo enviar el estado del pedido %s', order.commerce_order)
    return True


def safe_send_order_status_email(order_id, base_url=None):
    try:
        order = Order.objects.select_related('user').get(pk=order_id)
    except Order.DoesNotExist:
        return
    if not order.email:
        return
    try:
        send_order_status_email(order, base_url=base_url)
    except Exception:
        logger.exception('No se pudo enviar el cambio de estado del pedido %s', order.commerce_order)
