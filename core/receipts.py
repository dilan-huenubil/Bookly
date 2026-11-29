"""Generación de la boleta (comprobante de compra) en PDF con ReportLab."""
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

LOGO_PATH = Path(__file__).resolve().parent / 'static' / 'core' / 'images' / 'logo.png'

BROWN = colors.HexColor('#3d2c24')
TERRACOTTA = colors.HexColor('#b5663c')
CREAM = colors.HexColor('#f8f3ed')
BORDER = colors.HexColor('#e6ded4')
MUTED = colors.HexColor('#766e67')


def build_receipt_pdf(context):
    """Devuelve los bytes del PDF de la boleta a partir del contexto del pedido."""
    order = context['order']
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f'Boleta {order.commerce_order}',
        author='Bookly',
    )

    styles = getSampleStyleSheet()
    normal = ParagraphStyle('normal', parent=styles['Normal'], fontName='Helvetica', fontSize=10, leading=14)
    cell = ParagraphStyle('cell', parent=normal, fontSize=9.5, leading=12)
    cell_right = ParagraphStyle('cell_right', parent=cell, alignment=TA_RIGHT)
    header_title = ParagraphStyle('header_title', parent=normal, fontName='Helvetica-Bold', fontSize=18,
                                  leading=22, textColor=colors.white)
    header_sub = ParagraphStyle('header_sub', parent=normal, fontSize=10, textColor=colors.white)
    section = ParagraphStyle('section', parent=normal, fontName='Helvetica-Bold', fontSize=11,
                             textColor=BROWN, spaceBefore=6, spaceAfter=6)
    footer = ParagraphStyle('footer', parent=normal, fontSize=8.5, textColor=MUTED, alignment=1)

    story = []
    width = doc.width

    # Encabezado (logo de Bookly en la esquina superior izquierda)
    if LOGO_PATH.exists():
        logo_width = 42 * mm
        brand = Image(str(LOGO_PATH), width=logo_width, height=logo_width * 438 / 1171, mask='auto')
        brand.hAlign = 'LEFT'
    else:
        brand = Paragraph('( / ) Bookly', header_title)
    header = Table(
        [[brand,
          Paragraph(f'<b>BOLETA ELECTRÓNICA</b><br/>Orden N° {order.commerce_order}', header_sub)]],
        colWidths=[width * 0.5, width * 0.5],
    )
    header.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), BROWN),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ALIGN', (0, 0), (0, 0), 'LEFT'),
        ('ALIGN', (1, 0), (1, 0), 'RIGHT'),
        ('LEFTPADDING', (0, 0), (-1, -1), 12),
        ('RIGHTPADDING', (0, 0), (-1, -1), 12),
        ('TOPPADDING', (0, 0), (-1, -1), 14),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 14),
    ]))
    story += [header, Spacer(1, 8 * mm)]

    # Datos de la compra
    order_date = context['order_date'].strftime('%d/%m/%Y %H:%M')
    info_rows = [
        ['Orden:', order.commerce_order],
    ]
    if order.flow_order:
        info_rows.append(['Orden Flow:', order.flow_order])
    info_rows += [
        ['Fecha:', order_date],
        ['Comprador:', context['buyer_name']],
        ['Email:', order.email],
    ]
    if order.shipping_phone:
        info_rows.append(['Teléfono:', order.shipping_phone])
    if order.shipping_line1:
        address = order.shipping_line1
        if order.shipping_line2:
            address += f', {order.shipping_line2}'
        address += f', {order.shipping_comuna or ""}, {order.shipping_region or ""}'
        if order.shipping_postal_code:
            address += f' ({order.shipping_postal_code})'
        info_rows.append(['Despacho:', address])

    info_table = Table(
        [[Paragraph(f'<b>{label}</b>', cell), Paragraph(str(value or '-'), cell)] for label, value in info_rows],
        colWidths=[32 * mm, width - 32 * mm],
    )
    info_table.setStyle(TableStyle([
        ('TEXTCOLOR', (0, 0), (0, -1), BROWN),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
    ]))
    story += [Paragraph('Datos de la compra', section), info_table, Spacer(1, 6 * mm)]

    # Detalle de artículos
    rows = [[
        Paragraph('<b>SKU</b>', cell),
        Paragraph('<b>Artículo</b>', cell),
        Paragraph('<b>Cant.</b>', cell_right),
        Paragraph('<b>Precio unit.</b>', cell_right),
        Paragraph('<b>Total</b>', cell_right),
    ]]
    for item in context['items']:
        rows.append([
            Paragraph(str(item.get('sku') or '-'), cell),
            Paragraph(item['title'], cell),
            Paragraph(str(item['quantity']), cell_right),
            Paragraph(f"${item['unit_price']}", cell_right),
            Paragraph(f"${item['line_total']}", cell_right),
        ])
    rows.append(['', '', '', Paragraph('Subtotal artículos', cell_right), Paragraph(f"${context['subtotal']}", cell_right)])
    if order.coupon_code:
        rows.append(['', '', '', Paragraph('Cupón aplicado', cell_right), Paragraph(order.coupon_code.upper(), cell_right)])
    total_style = ParagraphStyle('total', parent=cell_right, fontName='Helvetica-Bold', fontSize=12,
                                 leading=15, textColor=TERRACOTTA)
    rows.append(['', '', '', Paragraph('TOTAL PAGADO', total_style),
                 Paragraph(f"${context['amount']} {order.currency}", total_style)])

    items_count = len(context['items'])
    items_table = Table(
        rows,
        colWidths=[width * 0.16, width * 0.38, width * 0.08, width * 0.19, width * 0.19],
        repeatRows=1,
    )
    items_table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), CREAM),
        ('LINEBELOW', (0, 0), (-1, 0), 1.2, BORDER),
        ('LINEBELOW', (0, 1), (-1, items_count), 0.5, BORDER),
        ('LINEABOVE', (3, -1), (-1, -1), 1.2, TERRACOTTA),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story += [Paragraph('Detalle', section), items_table, Spacer(1, 12 * mm)]

    story.append(Paragraph(
        'Gracias por comprar en Bookly. Conserva este comprobante para cualquier consulta '
        'sobre tu pedido. Puedes revisar el estado de tus compras en la sección "Mis Pedidos".',
        footer,
    ))

    doc.build(story)
    return buffer.getvalue()
