"""Fullscreen cartoon pistol & rebounding bullet easter egg overlay."""

from __future__ import annotations

import math
import time
from typing import Optional

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QRadialGradient,
    QScreen,
    QTransform,
)
from PySide6.QtWidgets import QWidget

RICOCHET_TOTAL_DURATION = 4.15


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _ease_out_cubic(t: float) -> float:
    x = _clamp01(t)
    return 1.0 - (1.0 - x) ** 3


def _ease_out_back(t: float) -> float:
    x = _clamp01(t)
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((x - 1.0) ** 3) + c1 * ((x - 1.0) ** 2)


def _star_path(cx: float, cy: float, outer_r: float, inner_r: float, points: int = 8, angle_offset: float = 0.0) -> QPainterPath:
    path = QPainterPath()
    total = points * 2
    for i in range(total):
        theta = angle_offset + (i * math.pi / points)
        r = outer_r if i % 2 == 0 else inner_r
        pt = QPointF(cx + r * math.cos(theta), cy + r * math.sin(theta))
        if i == 0:
            path.moveTo(pt)
        else:
            path.lineTo(pt)
    path.closeSubpath()
    return path


def _draw_giant_pistol(
    painter: QPainter,
    anchor: QPointF,
    u: float,
    angle_deg: float,
    scale_factor: float,
    muzzle_flash: float,
    alpha: float,
) -> tuple[QPointF, QPointF]:
    """Draw a huge front-3/4 foreshortened pistol aimed straight at the viewer; return (muzzle, grip)."""
    if alpha <= 0.01 or scale_factor <= 0.05:
        return anchor, anchor

    painter.save()
    painter.setOpacity(_clamp01(alpha))
    painter.translate(anchor)
    painter.rotate(angle_deg)
    painter.scale(scale_factor, scale_factor)

    outline = QPen(QColor("#0B0F0D"), max(2.5, 4.2 * u), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    # 1) Receding 3/4 perspective slide & rear frame (extending up-right behind muzzle face)
    side_slide = QPainterPath()
    side_slide.moveTo(-42.0 * u, -52.0 * u)
    side_slide.lineTo(14.0 * u, -80.0 * u)
    side_slide.lineTo(94.0 * u, -74.0 * u)
    side_slide.lineTo(96.0 * u, -2.0 * u)
    side_slide.lineTo(54.0 * u, 28.0 * u)
    side_slide.lineTo(-42.0 * u, -52.0 * u)
    painter.setPen(outline)
    painter.setBrush(QColor("#334155"))
    painter.drawPath(side_slide)

    # Rear slide serrations on receding side
    painter.setPen(QPen(QColor("#1E293B"), max(2.0, 3.0 * u), Qt.SolidLine, Qt.RoundCap))
    for i in range(4):
        sx = (62.0 + i * 8.0) * u
        painter.drawLine(QPointF(sx, -64.0 * u), QPointF(sx + 2.0 * u, -24.0 * u))

    # 2) Foreshortened grip extending downward (+Y)
    grip = QPainterPath()
    grip.moveTo(-26.0 * u, 36.0 * u)
    grip.lineTo(34.0 * u, 36.0 * u)
    grip.lineTo(56.0 * u, 148.0 * u)
    grip.lineTo(-10.0 * u, 154.0 * u)
    grip.closeSubpath()
    painter.setPen(outline)
    painter.setBrush(QColor("#1E293B"))
    painter.drawPath(grip)

    # Front grip texture lines
    painter.setPen(QPen(QColor("#334155"), max(2.0, 3.2 * u), Qt.SolidLine, Qt.RoundCap))
    for i in range(4):
        gy = (64.0 + i * 21.0) * u
        gx_off = i * 4.5 * u
        painter.drawLine(QPointF(-8.0 * u + gx_off, gy), QPointF(28.0 * u + gx_off, gy))

    # Front trigger guard + trigger centered under dustcover
    guard = QPainterPath()
    guard.moveTo(-18.0 * u, 36.0 * u)
    guard.quadTo(-16.0 * u, 88.0 * u, 8.0 * u, 86.0 * u)
    guard.quadTo(26.0 * u, 86.0 * u, 24.0 * u, 36.0 * u)
    painter.setPen(QPen(QColor("#0B0F0D"), max(2.5, 4.4 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawPath(guard)
    painter.setPen(QPen(QColor("#94A3B8"), max(2.0, 3.8 * u), Qt.SolidLine, Qt.RoundCap))
    painter.drawLine(QPointF(2.0 * u, 42.0 * u), QPointF(6.0 * u, 68.0 * u))

    # 3) Under-barrel steel dustcover & guide-rod stud
    painter.setPen(outline)
    painter.setBrush(QColor("#475569"))
    painter.drawRoundedRect(QRectF(-44.0 * u, 10.0 * u, 88.0 * u, 32.0 * u), 8.0 * u, 8.0 * u)
    painter.setBrush(QColor("#1E293B"))
    painter.drawEllipse(QPointF(0.0, 26.0 * u), 9.5 * u, 9.5 * u)

    # 4) Front blocky metallic slide face facing the user
    slide_grad = QLinearGradient(-56.0 * u, -54.0 * u, 56.0 * u, 26.0 * u)
    slide_grad.setColorAt(0.0, QColor("#CBD5E1"))
    slide_grad.setColorAt(0.45, QColor("#64748B"))
    slide_grad.setColorAt(1.0, QColor("#334155"))
    painter.setPen(outline)
    painter.setBrush(slide_grad)
    painter.drawRoundedRect(QRectF(-56.0 * u, -54.0 * u, 112.0 * u, 74.0 * u), 12.0 * u, 12.0 * u)

    # Bright top chamfer + coral-red front sight blade
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(241, 245, 249, 130))
    painter.drawRoundedRect(QRectF(-44.0 * u, -48.0 * u, 88.0 * u, 7.0 * u), 3.5 * u, 3.5 * u)
    painter.setPen(outline)
    painter.setBrush(QColor("#F87171"))
    painter.drawRoundedRect(QRectF(-9.0 * u, -68.0 * u, 18.0 * u, 16.0 * u), 3.5 * u, 3.5 * u)

    # 5) MASSIVE ROUND BARREL BORE STARING STRAIGHT AT THE USER
    bore_c = QPointF(0.0, -14.0 * u)
    painter.setPen(outline)
    painter.setBrush(QColor("#94A3B8"))
    painter.drawEllipse(bore_c, 31.0 * u, 31.0 * u)
    painter.setPen(QPen(QColor("#1E293B"), max(1.5, 2.5 * u)))
    painter.setBrush(QColor("#334155"))
    painter.drawEllipse(bore_c, 24.5 * u, 24.5 * u)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#050706"))
    painter.drawEllipse(bore_c, 19.0 * u, 19.0 * u)

    # Subtle rifling glint inside barrel rim
    painter.setPen(QPen(QColor(148, 163, 184, 115), max(1.4, 2.2 * u), Qt.SolidLine, Qt.RoundCap))
    painter.setBrush(Qt.NoBrush)
    painter.drawArc(QRectF(-15.0 * u, -29.0 * u, 30.0 * u, 30.0 * u), 45 * 16, 110 * 16)

    # 6) Dramatic muzzle flash straight out of the round bore toward camera
    if muzzle_flash > 0.01:
        f = _clamp01(muzzle_flash)
        painter.setPen(Qt.NoPen)
        glow = QRadialGradient(bore_c, 175.0 * u * f)
        glow.setColorAt(0.0, QColor(255, 255, 255, int(245 * f)))
        glow.setColorAt(0.35, QColor(254, 240, 138, int(215 * f)))
        glow.setColorAt(0.65, QColor(249, 115, 22, int(130 * f)))
        glow.setColorAt(1.0, QColor(249, 115, 22, 0))
        painter.setBrush(glow)
        painter.drawEllipse(bore_c, 175.0 * u * f, 175.0 * u * f)

        painter.setBrush(QColor(251, 191, 36, int(245 * f)))
        painter.drawPath(_star_path(bore_c.x(), bore_c.y(), 138.0 * u * f, 48.0 * u * f, points=10, angle_offset=0.18))
        painter.setBrush(QColor(255, 255, 255, int(250 * f)))
        painter.drawPath(_star_path(bore_c.x(), bore_c.y(), 82.0 * u * f, 30.0 * u * f, points=9, angle_offset=0.45))

    tf = painter.worldTransform()
    world_muzzle = tf.map(bore_c)
    world_grip = tf.map(QPointF(18.0 * u, 102.0 * u))
    painter.restore()
    return world_muzzle, world_grip


def _draw_headon_bullet(
    painter: QPainter,
    pos: QPointF,
    radius_px: float,
    squash_x: float = 1.0,
) -> None:
    """Draw a huge gleaming copper-gold bullet coming head-on straight at the viewer."""
    r = max(10.0, radius_px)
    painter.save()
    painter.translate(pos)
    painter.scale(squash_x, 1.0 / max(0.75, squash_x))

    # Motion burst aura
    halo = QRadialGradient(QPointF(0.0, 0.0), r * 1.75)
    halo.setColorAt(0.0, QColor(254, 240, 138, 175))
    halo.setColorAt(0.6, QColor(249, 115, 22, 85))
    halo.setColorAt(1.0, QColor(249, 115, 22, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(QPointF(0.0, 0.0), r * 1.75, r * 1.75)

    # Outer brass cartridge rim peeking behind nosecone
    painter.setPen(QPen(QColor("#1C1917"), max(2.4, r * 0.085)))
    painter.setBrush(QColor("#92400E"))
    painter.drawEllipse(QPointF(r * 0.06, -r * 0.06), r, r)

    # Gleaming rounded copper/gold nose facing camera
    nose_grad = QRadialGradient(QPointF(-r * 0.24, -r * 0.24), r * 1.15)
    nose_grad.setColorAt(0.0, QColor("#FEF9C3"))
    nose_grad.setColorAt(0.32, QColor("#FBBF24"))
    nose_grad.setColorAt(0.78, QColor("#D97706"))
    nose_grad.setColorAt(1.0, QColor("#78350F"))
    painter.setBrush(nose_grad)
    painter.drawEllipse(QPointF(0.0, 0.0), r * 0.88, r * 0.88)

    # Bold cartoon nose-tip highlight
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 215))
    painter.drawEllipse(QPointF(-r * 0.28, -r * 0.28), r * 0.24, r * 0.16)
    painter.restore()


def _draw_bill_arm(
    painter: QPainter,
    shoulder: QPointF,
    hand_pt: QPointF,
    u: float,
    alpha: float,
) -> None:
    """Draw a sleek Bill-Cipher-style black rubber-hose arm from eye shoulder to hand_pt."""
    if alpha <= 0.01:
        return
    painter.save()
    painter.setOpacity(_clamp01(alpha))

    # Arc cleanly out to the right so the rubber-hose arm clears the pistol slide down to the wrist.
    arc_x = max(shoulder.x(), hand_pt.x()) + 68.0 * u
    ctrl1 = QPointF(_lerp(shoulder.x(), arc_x, 0.72), shoulder.y() - 12.0 * u)
    ctrl2 = QPointF(max(hand_pt.x() + 48.0 * u, arc_x - 10.0 * u), hand_pt.y() - 36.0 * u)

    arm_path = QPainterPath(shoulder)
    arm_path.cubicTo(ctrl1, ctrl2, hand_pt)

    # Crisp pale rim + solid black noodle core (readable on dark and light wallpapers).
    arm_w = max(7.0, 14.0 * u)
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(QColor("#E2E8F0"), arm_w + max(2.6, 4.4 * u), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPath(arm_path)
    painter.setPen(QPen(QColor("#0B0E0D"), arm_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.drawPath(arm_path)
    painter.restore()


def _draw_bill_hand(
    painter: QPainter,
    hand_pt: QPointF,
    u: float,
    angle_deg: float,
    limp_amount: float,
    alpha: float,
) -> None:
    """Draw a cartoon 4-finger black gloved hand gripping the handle (or drooping when KO)."""
    if alpha <= 0.01:
        return
    painter.save()
    painter.setOpacity(_clamp01(alpha))
    painter.translate(hand_pt)
    painter.rotate(angle_deg * (1.0 - 0.8 * limp_amount) + 75.0 * limp_amount)

    outline = QPen(QColor("#E2E8F0"), max(1.6, 2.4 * u), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    fill = QColor("#0B0E0D")
    painter.setPen(outline)
    painter.setBrush(fill)

    # Palm
    painter.drawRoundedRect(QRectF(-16.0 * u, -16.0 * u, 34.0 * u, 32.0 * u), 12.0 * u, 12.0 * u)

    # 3 wrapped fingers across the handle + 1 pointing index finger along frame
    spread = limp_amount * 9.0 * u
    for idx in range(3):
        fy = (-4.0 + idx * 11.5) * u + spread * (idx * 0.4)
        fx = -28.0 * u - limp_amount * 4.0 * u
        painter.drawRoundedRect(QRectF(fx, fy - 4.5 * u, 24.0 * u, 10.5 * u), 5.0 * u, 5.0 * u)

    # Thumb curled over back of grip
    painter.drawRoundedRect(QRectF(-2.0 * u, -24.0 * u, 22.0 * u, 11.0 * u), 5.5 * u, 5.5 * u)
    painter.restore()


def _draw_giant_bullet(
    painter: QPainter,
    pos: QPointF,
    scale_px: float,
    angle_deg: float,
    squash_x: float = 1.0,
    trail_color: Optional[QColor] = None,
) -> None:
    """Draw a massive gleaming brass/copper cartoon bullet pointing along +X (then rotated)."""
    painter.save()
    painter.translate(pos)
    painter.rotate(angle_deg)
    painter.scale(squash_x, 1.0)

    r = max(8.0, scale_px)
    if trail_color is not None:
        painter.setPen(Qt.NoPen)
        trail_grad = QLinearGradient(-r * 3.4, 0.0, 0.0, 0.0)
        c0 = QColor(trail_color)
        c0.setAlpha(0)
        c1 = QColor(trail_color)
        c1.setAlpha(185)
        trail_grad.setColorAt(0.0, c0)
        trail_grad.setColorAt(1.0, c1)
        painter.setBrush(trail_grad)
        painter.drawPolygon(
            [
                QPointF(-r * 3.4, -r * 0.42),
                QPointF(-r * 0.4, -r * 0.56),
                QPointF(-r * 0.4, r * 0.56),
                QPointF(-r * 3.4, r * 0.42),
            ]
        )

    # Soft golden halo
    halo = QRadialGradient(QPointF(0.0, 0.0), r * 1.65)
    halo.setColorAt(0.0, QColor(253, 224, 71, 130))
    halo.setColorAt(1.0, QColor(251, 191, 36, 0))
    painter.setPen(Qt.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(QPointF(0.0, 0.0), r * 1.65, r * 1.65)

    # Brass/copper cartridge-shaped cartoon projectile
    body = QPainterPath()
    body.moveTo(-r * 0.95, -r * 0.54)
    body.lineTo(r * 0.12, -r * 0.54)
    body.quadTo(r * 1.15, -r * 0.48, r * 1.28, 0.0)
    body.quadTo(r * 1.15, r * 0.48, r * 0.12, r * 0.54)
    body.lineTo(-r * 0.95, r * 0.54)
    body.closeSubpath()

    grad = QLinearGradient(0.0, -r * 0.56, 0.0, r * 0.56)
    grad.setColorAt(0.0, QColor("#FEF08A"))
    grad.setColorAt(0.35, QColor("#F59E0B"))
    grad.setColorAt(0.85, QColor("#B45309"))
    grad.setColorAt(1.0, QColor("#78350F"))
    painter.setPen(QPen(QColor("#1C1917"), max(2.0, r * 0.09), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    painter.setBrush(grad)
    painter.drawPath(body)

    # Metallic crimp ring & glossy highlight
    painter.setPen(QPen(QColor("#92400E"), max(1.6, r * 0.08)))
    painter.drawLine(QPointF(-r * 0.58, -r * 0.50), QPointF(-r * 0.58, r * 0.50))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(255, 255, 255, 195))
    painter.drawRoundedRect(QRectF(-r * 0.42, -r * 0.36, r * 1.12, r * 0.18), r * 0.09, r * 0.09)

    painter.restore()


def _draw_monitor_glass_crack(
    painter: QPainter,
    impact_pt: QPointF,
    u: float,
    age: float,
    alpha: float,
) -> None:
    """Draw a large dramatic spiderweb crack & impact starburst right on the monitor center."""
    if age < 0.0 or alpha <= 0.01:
        return
    grow = _ease_out_cubic(age / 0.14)
    crack_r = 185.0 * u * grow

    painter.save()
    painter.setOpacity(_clamp01(alpha))

    # Impact glow + flash starburst during first 0.35s
    if age < 0.35:
        fp = 1.0 - (age / 0.35)
        glow = QRadialGradient(impact_pt, 160.0 * u)
        glow.setColorAt(0.0, QColor(255, 255, 255, int(230 * fp)))
        glow.setColorAt(0.45, QColor(253, 224, 71, int(150 * fp)))
        glow.setColorAt(1.0, QColor(253, 224, 71, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(impact_pt, 160.0 * u, 160.0 * u)

        painter.setBrush(QColor(255, 255, 255, int(245 * fp)))
        painter.drawPath(_star_path(impact_pt.x(), impact_pt.y(), 120.0 * u * (0.7 + 0.5 * (1.0 - fp)), 36.0 * u, points=10))

    # Concentric jagged shatter rings
    painter.setBrush(Qt.NoBrush)
    for ring_scale, width_px, col in (
        (0.32, 3.2 * u, QColor(255, 255, 255, 225)),
        (0.60, 2.2 * u, QColor(224, 242, 254, 185)),
    ):
        rr = crack_r * ring_scale
        ring = QPainterPath()
        pts = 11
        for i in range(pts + 1):
            ang = (i / pts) * 2.0 * math.pi + 0.15
            wobble = 1.0 + 0.14 * math.sin(i * 2.7)
            pt = QPointF(impact_pt.x() + math.cos(ang) * rr * wobble, impact_pt.y() + math.sin(ang) * rr * wobble)
            if i == 0:
                ring.moveTo(pt)
            else:
                ring.lineTo(pt)
        painter.setPen(QPen(QColor(15, 23, 42, 160), width_px + 2.2 * u, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(ring)
        painter.setPen(QPen(col, width_px, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(ring)

    # Radial jagged fracture rays
    rays = (
        (-162, 0.95),
        (-118, 0.85),
        (-74, 1.00),
        (-28, 0.90),
        (16, 0.88),
        (58, 0.96),
        (104, 0.82),
        (146, 0.92),
    )
    for deg, len_mul in rays:
        rad = math.radians(deg)
        r_len = crack_r * len_mul
        mid = QPointF(
            impact_pt.x() + math.cos(rad + 0.08) * (r_len * 0.48),
            impact_pt.y() + math.sin(rad + 0.08) * (r_len * 0.48),
        )
        end = QPointF(
            impact_pt.x() + math.cos(rad) * r_len,
            impact_pt.y() + math.sin(rad) * r_len,
        )
        ray = QPainterPath(impact_pt)
        ray.lineTo(mid)
        ray.lineTo(end)
        painter.setPen(QPen(QColor(15, 23, 42, 175), max(2.2, 4.4 * u), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(ray)
        painter.setPen(QPen(QColor(240, 249, 255, 235), max(1.4, 2.5 * u), Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawPath(ray)

    painter.restore()


def paint_ricochet_frame(
    painter: QPainter,
    rect: QRectF,
    eye_center: QPointF,
    t: float,
) -> None:
    """Paint one 60fps frame of the giant pistol -> monitor ricochet -> eye self-KO scene."""
    if t < 0.0 or t > RICOCHET_TOTAL_DURATION or rect.width() <= 0 or rect.height() <= 0:
        return

    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)

    u = max(0.70, min(2.20, min(rect.width(), rect.height()) / 720.0))
    cx = rect.center().x()
    cy = rect.center().y()
    impact_pt = QPointF(cx, cy + 32.0 * u)

    # Giant front-facing pistol upper-right / upper-middle beside the eye, staring straight at the user!
    base_gun = QPointF(
        min(rect.right() - 140.0 * u, max(eye_center.x() + 185.0 * u, cx + 175.0 * u)),
        min(rect.bottom() - 240.0 * u, eye_center.y() + 148.0 * u),
    )
    steady_angle = -6.0
    shoulder_pt = QPointF(eye_center.x() + 31.0, eye_center.y() + 4.0)

    gun_alpha = 1.0
    arm_alpha = 1.0
    gun_angle = steady_angle
    gun_scale = 1.0
    gun_offset = QPointF(0.0, 0.0)
    muzzle_flash = 0.0
    limp_amount = 0.0

    if t < 0.55:
        p = _ease_out_back(t / 0.55)
        gun_offset = QPointF(_lerp(-80.0 * u, 0.0, p), _lerp(-60.0 * u, 0.0, p))
        gun_scale = _lerp(0.45, 1.0, max(0.2, p))
        gun_angle = _lerp(steady_angle + 12.0, steady_angle, p)
        gun_alpha = _clamp01(t / 0.20)
        arm_alpha = _clamp01(t / 0.18)
    elif t < 0.78:
        flash_p = _clamp01((t - 0.55) / 0.19)
        muzzle_flash = math.sin(flash_p * math.pi)
        recoil_p = math.sin(_clamp01((t - 0.55) / 0.23) * math.pi)
        gun_scale = 1.0 - 0.13 * recoil_p
        gun_offset = QPointF(16.0 * u * recoil_p, -22.0 * u * recoil_p)
        gun_angle = steady_angle - 7.0 * recoil_p
    elif 1.75 <= t < 2.65:
        tremor = math.sin(t * 48.0) * 3.2 * u
        gun_offset = QPointF(tremor, tremor * 0.6)
        gun_angle = steady_angle + math.sin(t * 40.0) * 2.5
    elif t >= 2.65:
        drop_p = _clamp01((t - 2.65) / 0.85)
        limp_amount = _ease_out_cubic(min(1.0, drop_p * 1.4))
        gun_offset = QPointF(75.0 * u * drop_p, 620.0 * u * (drop_p * drop_p))
        gun_angle = steady_angle + 54.0 * drop_p
        gun_alpha = max(0.0, 1.0 - drop_p * 1.2)
        if t > 3.25:
            arm_alpha = max(0.0, 1.0 - (t - 3.25) / 0.85)

    # Draw monitor glass crack whenever t >= 1.15s.
    if t >= 1.15:
        crack_alpha = 1.0
        if t > 3.10:
            crack_alpha = max(0.0, 1.0 - (t - 3.10) / 1.05)
        _draw_monitor_glass_crack(painter, impact_pt, u, t - 1.15, crack_alpha)

    gun_pos = QPointF(base_gun.x() + gun_offset.x(), base_gun.y() + gun_offset.y())
    steady_muzzle = (
        QTransform()
        .translate(base_gun.x(), base_gun.y())
        .rotate(steady_angle)
        .map(QPointF(0.0, -14.0 * u))
    )
    grip_hand_pt = (
        QTransform()
        .translate(gun_pos.x(), gun_pos.y())
        .rotate(gun_angle)
        .scale(gun_scale, gun_scale)
        .map(QPointF(18.0 * u, 102.0 * u))
    )
    limp_hand_pt = QPointF(shoulder_pt.x() + 58.0 * u, shoulder_pt.y() + 185.0 * u)
    hand_pt = QPointF(
        _lerp(grip_hand_pt.x(), limp_hand_pt.x(), limp_amount),
        _lerp(grip_hand_pt.y(), limp_hand_pt.y(), limp_amount),
    )

    if arm_alpha > 0.01:
        _draw_bill_arm(painter, shoulder_pt, hand_pt, u, arm_alpha)

    if gun_alpha > 0.01:
        drawn_muzzle, drawn_grip = _draw_giant_pistol(
            painter, gun_pos, u, gun_angle, gun_scale, muzzle_flash, gun_alpha
        )
        if t < 0.60:
            steady_muzzle = drawn_muzzle
        if limp_amount < 0.05:
            hand_pt = drawn_grip

    if arm_alpha > 0.01:
        _draw_bill_hand(painter, hand_pt, u, gun_angle, limp_amount, arm_alpha)

    # Outgoing giant head-on bullet blasting straight toward user / monitor glass (0.55s -> 1.15s)!
    if 0.55 <= t < 1.15:
        bp = _clamp01((t - 0.55) / 0.60)
        eased = bp ** 0.78
        b_pos = QPointF(
            _lerp(steady_muzzle.x(), impact_pt.x(), eased),
            _lerp(steady_muzzle.y(), impact_pt.y(), eased),
        )
        b_radius = _lerp(18.0 * u, 62.0 * u, eased)
        _draw_headon_bullet(painter, b_pos, b_radius)

    # Brief squash at glass bounce (1.15s -> 1.60s) before rebounding upward toward the eye!
    elif 1.15 <= t < 1.60:
        sp = _clamp01((t - 1.15) / 0.45)
        bounce_y = impact_pt.y() - math.sin(sp * math.pi) * (24.0 * u)
        squash = 0.68 + 0.32 * sp
        if sp < 0.55:
            _draw_headon_bullet(painter, QPointF(impact_pt.x(), bounce_y), 58.0 * u, squash_x=squash)
        else:
            fp = (sp - 0.55) / 0.45
            b_ang = math.degrees(math.atan2(eye_center.y() - impact_pt.y(), eye_center.x() - impact_pt.x()))
            _draw_giant_bullet(painter, QPointF(impact_pt.x(), bounce_y), 52.0 * u, b_ang, squash_x=_lerp(0.65, 1.0, fp))

    # Rebounding giant bullet flying straight into top-center eye (1.60s -> 2.65s)!
    elif 1.60 <= t < 2.65:
        rp = _clamp01((t - 1.60) / 1.05)
        # Slow dramatic hang as the eye realizes, then accelerate hard into eye!
        flight = 0.22 * rp + 0.78 * (rp ** 2.6)
        b_pos = QPointF(
            _lerp(impact_pt.x(), eye_center.x(), flight),
            _lerp(impact_pt.y(), eye_center.y(), flight),
        )
        b_scale = _lerp(52.0 * u, 26.0 * u, flight)
        b_ang = math.degrees(math.atan2(eye_center.y() - impact_pt.y(), eye_center.x() - impact_pt.x()))
        _draw_giant_bullet(painter, b_pos, b_scale, b_ang, trail_color=QColor("#F87171"))

    # Self-KO starburst & shockwave ring centered on eye_center (2.65s -> 3.35s)!
    if 2.65 <= t <= 3.35:
        hp = _clamp01((t - 2.65) / 0.70)
        alpha = max(0.0, 1.0 - hp)
        if hp < 0.55:
            bp = hp / 0.55
            br = (55.0 + 75.0 * bp) * u
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(248, 113, 113, int(235 * (1.0 - bp))))
            painter.drawPath(_star_path(eye_center.x(), eye_center.y(), br, br * 0.42, points=9, angle_offset=0.3))
            painter.setBrush(QColor(255, 255, 255, int(245 * (1.0 - bp))))
            painter.drawPath(_star_path(eye_center.x(), eye_center.y(), br * 0.58, br * 0.22, points=8))

        sw_r = (36.0 + 145.0 * _ease_out_cubic(hp)) * u
        sw_pen = QPen(QColor(248, 113, 113, int(210 * alpha)), max(2.0, 5.0 * u * alpha))
        painter.setPen(sw_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(eye_center, sw_r, sw_r)

    painter.restore()


class RicochetOverlay(QWidget):
    """Click-through fullscreen cartoon pistol & monitor-ricochet easter egg overlay."""

    finished = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        self._playing = False
        self._start_ts = 0.0
        self._eye_center = QPointF(400.0, 48.0)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._on_tick)

    @property
    def is_playing(self) -> bool:
        return self._playing

    def play(self, eye_global_center: QPoint, screen: Optional[QScreen] = None) -> None:
        """Display the fullscreen ricochet animation targeting eye_global_center."""
        target_screen = (
            screen
            or QGuiApplication.screenAt(eye_global_center)
            or QGuiApplication.primaryScreen()
        )
        if target_screen is not None:
            geom = target_screen.geometry()
            self.setGeometry(geom)
            self._eye_center = QPointF(
                float(eye_global_center.x() - geom.left()),
                float(eye_global_center.y() - geom.top()),
            )
        else:
            self._eye_center = QPointF(float(eye_global_center.x()), float(eye_global_center.y()))

        self._playing = True
        self._start_ts = time.monotonic()
        self.show()
        self.raise_()
        if not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def abort(self) -> None:
        """Cancel and hide the overlay immediately without emitting finished."""
        self._anim_timer.stop()
        self._playing = False
        self.hide()

    def _on_tick(self) -> None:
        if not self._playing:
            self._anim_timer.stop()
            return
        elapsed = time.monotonic() - self._start_ts
        if elapsed >= RICOCHET_TOTAL_DURATION:
            self._anim_timer.stop()
            self._playing = False
            self.hide()
            self.finished.emit()
            return
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        if not self._playing:
            return
        elapsed = max(0.0, time.monotonic() - self._start_ts)
        painter = QPainter(self)
        try:
            paint_ricochet_frame(painter, QRectF(self.rect()), self._eye_center, elapsed)
        finally:
            painter.end()
