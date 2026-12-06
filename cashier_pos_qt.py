#!/usr/bin/env python3
"""
PARADISE RESTAURANT — Native PySide6 (Qt 6) Desktop Cashier POS Application
Features:
  - Luxury 60 FPS Cinematic Entrance Curtain (radial emerald spotlight, rotating gold filigree,
    specular shimmer sweep across the Paradise crest, expanding gold rule, and smooth dissolve)
  - Spatial Welcome Hub with clear visual choices & live shift overview
  - Spacious, dedicated full-screen workspaces
  - Trilingual (FR / EN / AR with RTL layout support)
  - Works offline with local SQLite or live-synced with Render Cloud (--cloud)

Usage:
  python3 cashier_pos_qt.py              # Local SQLite mode (~/paradise_v2/paradise_v2.db)
  python3 cashier_pos_qt.py --cloud      # Live Render Cloud sync mode
  python3 cashier_pos_qt.py --fullscreen # Kiosk fullscreen mode
  python3 cashier_pos_qt.py --no-intro   # Skip cinematic entrance animation
"""

import argparse
import csv
import html
import json
import math
import os
import random
import re
import sqlite3
import struct
import sys
import time
import urllib.error
import urllib.request
import wave
from datetime import datetime, timedelta

from PySide6.QtCore import (
    QEasingCurve, QMarginsF, QParallelAnimationGroup, QPointF, QPropertyAnimation, QRectF, QSizeF, Qt, QThread,
    QTimer, QUrl, Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QFont,
    QFontDatabase,
    QIcon,
    QImage,
    QPageLayout,
    QPageSize,
    QPixmap,
    QTextDocument,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtSvg import QSvgRenderer

try:
    from PySide6.QtMultimedia import QSoundEffect
except ImportError:  # Qt Multimedia not installed: fall back to the system beep
    QSoundEffect = None

import table_security as ts
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("PARADISE_DB_PATH", os.path.join(BASE_DIR, "paradise_v2.db"))
ICON_PATH = os.path.join(BASE_DIR, "paradise_icon.png")
DEFAULT_CLOUD_URL = "https://paradise-restaurant-qr.onrender.com"
CREST_SVG_PATH = os.path.join(BASE_DIR, "static", "crest.svg")
FONT_DIR = os.path.join(BASE_DIR, "assets", "fonts")


# ==============================================================================
# 0. BRAND & ORDER-TEXT HELPERS
# ==============================================================================
def crest_pixmap(height: int, dpr: float = 2.0) -> QPixmap:
    """The gold P-monogram crest (static/crest.svg) as a crisp pixmap."""
    w = int(round(height * 200 / 240))
    pm = QPixmap(int(w * dpr), int(height * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    if os.path.exists(CREST_SVG_PATH):
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        QSvgRenderer(CREST_SVG_PATH).render(painter, QRectF(0, 0, w * dpr, height * dpr))
        painter.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def crest_image(height: int) -> QImage:
    return crest_pixmap(height, 1.0).toImage()


def split_order_items(items: str) -> list[dict]:
    """Parse the order text written by the customer page / cashiers.

    "2x Burger Paradise (V-H 200g) [Sauce: Algérienne + Harissa · Menu Frites + Boisson · Note: bien cuit], 1x Eau"
    -> [{"qty": 2, "name": "Burger Paradise (V-H 200g)", "options": ["Sauce: …", "Menu Frites + Boisson", "Note: …"]},
        {"qty": 1, "name": "Eau", "options": []}]
    """
    parts, cur, depth = [], [], 0
    for ch in str(items or ""):
        if ch in "[(":
            depth += 1
        elif ch in "])":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    out = []
    for raw in parts:
        raw = raw.strip()
        if not raw:
            continue
        options: list[str] = []
        m = re.match(r"^(.*?)\s*\[(.*)\]\s*$", raw)
        if m:
            raw = m.group(1).strip()
            options = [o.strip() for o in m.group(2).split("·") if o.strip()]
        q = re.match(r"^(\d+)\s*x\s+(.+)$", raw, re.IGNORECASE)
        qty, name = (int(q.group(1)), q.group(2).strip()) if q else (1, raw)
        out.append({"qty": qty, "name": name, "options": options})
    return out


def _chime_wav_path() -> str:
    """Synthesise (once) a soft two-tone bell for new orders and waiter calls."""
    cache_dir = os.path.join(os.path.expanduser("~"), ".cache", "paradise_pos")
    path = os.path.join(cache_dir, "chime_v1.wav")
    if os.path.exists(path):
        return path
    os.makedirs(cache_dir, exist_ok=True)
    rate, dur = 44100, 1.5
    notes = ((0.0, 1318.5), (0.17, 1760.0))  # E6 then A6
    frames = bytearray()
    for i in range(int(rate * dur)):
        t = i / rate
        v = 0.0
        for start, f in notes:
            if t >= start:
                tt = t - start
                env = math.exp(-tt * 3.4) * min(1.0, tt * 250)
                v += env * (0.55 * math.sin(2 * math.pi * f * tt)
                            + 0.20 * math.sin(2 * math.pi * f * 2.76 * tt) * math.exp(-tt * 6)
                            + 0.10 * math.sin(2 * math.pi * f * 5.40 * tt) * math.exp(-tt * 9))
        frames += struct.pack("<h", int(max(-1.0, min(1.0, v * 0.34)) * 32767))
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


class BellChime:
    def __init__(self, parent=None):
        self._last = 0.0
        self._effect = None
        if QSoundEffect is not None:
            try:
                self._effect = QSoundEffect(parent)
                self._effect.setSource(QUrl.fromLocalFile(_chime_wav_path()))
                self._effect.setVolume(0.6)
            except Exception:
                self._effect = None

    def play(self):
        now = time.monotonic()
        if now - self._last < 1.2:
            return
        self._last = now
        if self._effect is not None and self._effect.status() != QSoundEffect.Status.Error:
            self._effect.play()
        else:
            QApplication.beep()


# ==============================================================================
# 1. TRILINGUAL DICTIONARY (FR / EN / AR)
# ==============================================================================
I18N = {
    "fr": {
        "app_title": "PARADISE RESTAURANT — Espace Caisse & Gestion",
        "brand_tagline": "ESPACE CAISSE & GESTION DU RESTAURANT",
        "mode_local": "● Base Locale SQLite",
        "mode_cloud": "● Synchronisation Cloud",
        "btn_home": "🏠  Accueil",
        "btn_intro": "✨ Intro",
        "btn_calc_f2": "🧮 Calculatrice (F2)",
        "btn_fullscreen": "⛶ Plein Écran",
        "waiter_alert_prefix": "🚨 APPELS SERVEUR EN DIRECT :",
        "resolve_btn": "Traité ✓",

        # Cinematic Entrance
        "intro_sub": "TLEMCEN  •  GASTRONOMIE & EXCELLENCE",
        "intro_role": "TERMINAL CAISSE & GESTION DU RESTAURANT",
        "intro_step_1": "Initialisation de l'espace Paradise...",
        "intro_step_2": "Chargement de la carte & des stocks...",
        "intro_step_3": "Connexion aux tables QR en direct...",
        "intro_step_4": "Bienvenue — Prêt pour le service",
        "intro_skip": "Cliquer ou appuyer sur Espace pour entrer →",

        # Welcome Hub
        "welcome_kicker": "BIENVENUE DANS VOTRE ESPACE DE TRAVAIL",
        "welcome_heading": "PARADISE RESTAURANT",
        "welcome_sub": "Choisissez un module ci-dessous pour gérer les commandes, la salle, le stock ou la carte.",
        "stat_active_orders": "Commandes en Cours",
        "stat_today_rev": "Recette du Jour",
        "stat_menu_items": "Plats sur la Carte",
        "stat_low_stock": "Alertes Stock Bas",

        "card_pos_title": "Commande Comptoir",
        "card_pos_desc": "Créer un nouveau ticket comptoir ou table, encaisser et imprimer le reçu.",
        "card_pos_badge": "Nouveau Ticket →",

        "card_live_title": "Commandes en Direct",
        "card_live_desc": "Suivre les commandes QR des tables et du comptoir par étape de préparation.",
        "card_live_badge": "en cours",

        "card_stock_title": "Gestion de Stock",
        "card_stock_desc": "Contrôler les ingrédients, ajuster les quantités et surveiller les seuils bas.",
        "card_stock_badge": "alertes",

        "card_menu_title": "Gestion de Menu",
        "card_menu_desc": "Ajouter ou supprimer des plats, modifier les prix et marquer les ruptures.",
        "card_menu_badge": "articles",

        "card_sales_title": "Gestion de Vente",
        "card_sales_desc": "Consulter le chiffre d'affaires, le classement des plats et exporter en CSV.",
        "card_sales_badge": "Rapports & CSV →",

        "card_calc_title": "Calculatrice & Monnaie",
        "card_calc_desc": "Calculatrice rapide et calcul automatique du rendu de monnaie en Dinars.",
        "card_calc_badge": "Ouvrir (F2) →",

        # Counter POS
        "pos_catalog_title": "SÉLECTION DES PLATS",
        "search_dish": "Rechercher un plat par nom...",
        "all_categories": "Toutes les Catégories",
        "ticket_title": "TICKET EN COURS",
        "btn_clear": "Vider le ticket",
        "channel_counter": "🧾 Commande Comptoir (Emporter / Direct)",
        "channel_table": "🍽️ Service en Salle (Table N° 1–32)",
        "kitchen_note": "Ajouter une note cuisine (ex: sans oignon, bien cuit)...",
        "total_due": "TOTAL À PAYER",
        "btn_change": "💵 Rendu Monnaie",
        "btn_checkout": "✅ ENCAISSER & ENVOYER",
        "empty_ticket": "Aucun article dans le ticket.\nCliquez sur un plat à gauche pour commencer.",
        "avail_yes": "DISPONIBLE",
        "avail_no": "ÉPUISÉ",

        # Live Orders Board
        "live_board_title": "SUIVI DES COMMANDES EN DIRECT (TABLES QR & COMPTOIR)",
        "lane_pending": "🟡  EN ATTENTE DE VALIDATION",
        "lane_preparing": "🔵  EN PRÉPARATION CUISINE",
        "lane_ready": "🟢  PRÊTES À SERVIR / ENCAISSER",
        "btn_refresh": "🔄 Actualiser",
        "st_pending": "En attente",
        "st_preparing": "En préparation",
        "st_ready": "Prête",
        "st_paid": "Encaissée",
        "st_cancelled": "Annulée",
        "act_prepare": "👨‍🍳 Lancer Préparation",
        "act_ready": "✅ Marquer Prête",
        "act_pay": "💵 Encaisser",
        "act_receipt": "🖨️ Reçu",
        "act_cancel": "Annuler",

        # Stock
        "stock_title": "INVENTAIRE & GESTION DE STOCK",
        "kpi_stock_total": "Articles Référencés",
        "kpi_stock_low": "Alertes Stock Bas",
        "kpi_stock_val": "Valeur Estimée du Stock",
        "search_stock": "Rechercher un ingrédient...",
        "low_only": "Afficher uniquement le stock bas",
        "btn_add_stock": "+ Nouvel Article Stock",
        "col_item": "Article",
        "col_cat": "Catégorie",
        "col_qty": "Quantité Actuelle",
        "col_min": "Seuil Alerte",
        "col_cost": "Coût Unitaire",
        "col_adjust": "Ajustement Rapide",
        "col_actions": "Actions",

        # Menu
        "menu_title": "GESTION COMPLÈTE DE LA CARTE",
        "btn_add_dish": "+ Ajouter un Nouveau Plat",
        "col_dish": "Nom du Plat",
        "col_desc": "Description",
        "col_price": "Prix (DA)",
        "col_status": "Disponibilité",

        # Sales
        "sales_title": "RAPPORT & GESTION DES VENTES",
        "period_today": "Aujourd'hui",
        "period_7d": "7 derniers jours",
        "period_all": "Tout l'historique",
        "src_all": "Comptoir + Tables QR",
        "src_counter": "Comptoir uniquement",
        "src_qr": "Tables QR uniquement",
        "btn_export_csv": "📥 Exporter CSV",
        "kpi_rev": "Chiffre d'Affaires",
        "kpi_orders": "Commandes Validées",
        "kpi_avg": "Panier Moyen",
        "kpi_split": "Comptoir / Tables QR",
        "top_dishes": "🏆 TOP PLATS VENDUS",
        "sales_journal": "📜 JOURNAL DÉTAILLÉ DES VENTES",
        "col_time": "Date / Heure",
        "col_channel": "Canal",
        "col_items": "Articles",
        "col_total": "Total",

        # Calculator & Dialogs
        "calc_std_tab": "🧮 Calculatrice",
        "calc_change_tab": "💵 Rendu Monnaie (DA)",
        "order_amount": "Montant de la Commande (DA)",
        "cash_given": "Espèces Reçues du Client (DA)",
        "change_due": "MONNAIE À RENDRE",
        "missing_due": "MONTANT MANQUANT",
        "receipt_preview": "Ticket de Caisse 80mm",
        "btn_print": "🖨️ Imprimer",
        "btn_close": "Fermer",
        "btn_save": "Enregistrer",
        "btn_cancel": "Annuler",
        "confirm_delete": "Confirmer la suppression définitive ?",
        "btn_regen_qr": "🔐 Régénérer QR Table",
        "regen_title": "Régénérer le QR code d'une table",
        "regen_desc": "Invalide immédiatement l'ancien QR code de la table choisie (photo, copie, farce depuis l'extérieur…) et crée un nouveau lien signé. Réimprimez ensuite la nouvelle carte.",
        "regen_table": "Table :",
        "regen_btn": "Régénérer QR Table",
        "regen_confirm": "Invalider le QR code actuel de la table {n} ?\nL'ancienne carte imprimée ne fonctionnera plus.",
        "regen_done": "✅ Table {n} : nouveau QR code généré.",
        "regen_env": "Render : pour conserver ce changement après un redémarrage, réglez PARADISE_TABLE_VERSIONS = {env}",
        "regen_fail": "Échec de la régénération : {err}",
        "btn_print_card": "🖨️ Imprimer la carte",
        "btn_open_folder": "📂 Dossier QR",
        "order_refused": "Commande refusée par le serveur :\n{err}\n\nVérifiez la clé personnel (PARADISE_STAFF_KEY).",
        "receipt_thanks": "Merci de votre visite !",
    },
    "en": {
        "app_title": "PARADISE RESTAURANT — Cashier & POS Workspace",
        "brand_tagline": "CASHIER & RESTAURANT MANAGEMENT",
        "mode_local": "● Local SQLite DB",
        "mode_cloud": "● Cloud Sync Active",
        "btn_home": "🏠  Home Hub",
        "btn_intro": "✨ Intro",
        "btn_calc_f2": "🧮 Calculator (F2)",
        "btn_fullscreen": "⛶ Fullscreen",
        "waiter_alert_prefix": "🚨 LIVE WAITER CALLS:",
        "resolve_btn": "Done ✓",

        "intro_sub": "TLEMCEN  •  FINE DINING & EXCELLENCE",
        "intro_role": "CASHIER & RESTAURANT MANAGEMENT TERMINAL",
        "intro_step_1": "Initializing Paradise workspace...",
        "intro_step_2": "Loading menu catalog & inventory...",
        "intro_step_3": "Connecting live QR table channels...",
        "intro_step_4": "Welcome — Ready for service",
        "intro_skip": "Click anywhere or press Space to enter →",

        "welcome_kicker": "WELCOME TO YOUR CASHIER WORKSPACE",
        "welcome_heading": "PARADISE RESTAURANT",
        "welcome_sub": "Choose a workspace below to take counter orders, track live QR tables, manage stock, or update the menu.",
        "stat_active_orders": "Active Orders",
        "stat_today_rev": "Today's Revenue",
        "stat_menu_items": "Menu Dishes",
        "stat_low_stock": "Low Stock Alerts",

        "card_pos_title": "Counter Order (POS)",
        "card_pos_desc": "Create a new counter or table ticket, process checkout, and print an 80mm receipt.",
        "card_pos_badge": "New Ticket →",

        "card_live_title": "Live Orders Queue",
        "card_live_desc": "Monitor incoming QR table & counter orders across preparation stages.",
        "card_live_badge": "active",

        "card_stock_title": "Stock & Inventory",
        "card_stock_desc": "Track ingredient levels, adjust quantities in one tap, and monitor low-stock alerts.",
        "card_stock_badge": "alerts",

        "card_menu_title": "Menu Management",
        "card_menu_desc": "Add or remove dishes, update prices instantly, and toggle sold-out status.",
        "card_menu_badge": "items",

        "card_sales_title": "Sales & Reports",
        "card_sales_desc": "Review revenue KPIs, counter vs. QR breakdown, top dishes, and CSV export.",
        "card_sales_badge": "Analytics & CSV →",

        "card_calc_title": "Calculator & Change",
        "card_calc_desc": "Fast arithmetic keypad and instant Algerian Dinar cash change calculator.",
        "card_calc_badge": "Open (F2) →",

        "pos_catalog_title": "SELECT DISHES",
        "search_dish": "Search dish by name...",
        "all_categories": "All Categories",
        "ticket_title": "CURRENT TICKET",
        "btn_clear": "Clear Ticket",
        "channel_counter": "🧾 Counter Order (Takeaway / Walk-in)",
        "channel_table": "🍽️ Dining Room Table (#1–32)",
        "kitchen_note": "Add kitchen note (e.g. no onions, well done)...",
        "total_due": "TOTAL DUE",
        "btn_change": "💵 Change Calc",
        "btn_checkout": "✅ CHECKOUT & SEND",
        "empty_ticket": "No items in the ticket yet.\nClick any dish on the left to add it.",
        "avail_yes": "AVAILABLE",
        "avail_no": "SOLD OUT",

        "live_board_title": "LIVE ORDERS BOARD (QR TABLES & COUNTER)",
        "lane_pending": "🟡  PENDING APPROVAL",
        "lane_preparing": "🔵  PREPARING IN KITCHEN",
        "lane_ready": "🟢  READY TO SERVE / PAY",
        "btn_refresh": "🔄 Refresh",
        "st_pending": "Pending",
        "st_preparing": "Preparing",
        "st_ready": "Ready",
        "st_paid": "Paid",
        "st_cancelled": "Cancelled",
        "act_prepare": "👨‍🍳 Start Cooking",
        "act_ready": "✅ Mark Ready",
        "act_pay": "💵 Mark Paid",
        "act_receipt": "🖨️ Receipt",
        "act_cancel": "Cancel",

        "stock_title": "INVENTORY & STOCK CONTROL",
        "kpi_stock_total": "Tracked Stock Items",
        "kpi_stock_low": "Low Stock Alerts",
        "kpi_stock_val": "Estimated Stock Value",
        "search_stock": "Search ingredient...",
        "low_only": "Show low stock only",
        "btn_add_stock": "+ New Stock Item",
        "col_item": "Item",
        "col_cat": "Category",
        "col_qty": "Current Qty",
        "col_min": "Alert Threshold",
        "col_cost": "Unit Cost",
        "col_adjust": "Quick Adjust",
        "col_actions": "Actions",

        "menu_title": "FULL MENU MANAGEMENT",
        "btn_add_dish": "+ Add New Dish",
        "col_dish": "Dish Name",
        "col_desc": "Description",
        "col_price": "Price (DA)",
        "col_status": "Availability",

        "sales_title": "SALES ANALYTICS & JOURNAL",
        "period_today": "Today",
        "period_7d": "Last 7 Days",
        "period_all": "All Time",
        "src_all": "Counter + QR Tables",
        "src_counter": "Counter Only",
        "src_qr": "QR Tables Only",
        "btn_export_csv": "📥 Export CSV",
        "kpi_rev": "Total Revenue",
        "kpi_orders": "Completed Orders",
        "kpi_avg": "Average Ticket",
        "kpi_split": "Counter / QR Tables",
        "top_dishes": "🏆 TOP SELLING DISHES",
        "sales_journal": "📜 DETAILED SALES JOURNAL",
        "col_time": "Date / Time",
        "col_channel": "Channel",
        "col_items": "Items",
        "col_total": "Total",

        "calc_std_tab": "🧮 Calculator",
        "calc_change_tab": "💵 Change Due (DA)",
        "order_amount": "Order Amount (DA)",
        "cash_given": "Cash Received (DA)",
        "change_due": "CHANGE TO RETURN",
        "missing_due": "AMOUNT SHORT",
        "receipt_preview": "80mm Thermal Receipt",
        "btn_print": "🖨️ Print",
        "btn_close": "Close",
        "btn_save": "Save",
        "btn_cancel": "Cancel",
        "confirm_delete": "Confirm permanent deletion?",
        "btn_regen_qr": "🔐 Regenerate Table QR",
        "regen_title": "Regenerate a table QR code",
        "regen_desc": "Instantly invalidates the selected table's old QR code (photo, copy, outside prank…) and creates a new signed link. Then print the new card.",
        "regen_table": "Table:",
        "regen_btn": "Regenerate Table QR",
        "regen_confirm": "Invalidate the current QR code of table {n}?\nThe old printed card will stop working.",
        "regen_done": "✅ Table {n}: new QR code generated.",
        "regen_env": "Render: to keep this change after a restart, set PARADISE_TABLE_VERSIONS = {env}",
        "regen_fail": "Regeneration failed: {err}",
        "btn_print_card": "🖨️ Print card",
        "btn_open_folder": "📂 QR folder",
        "order_refused": "The server refused the order:\n{err}\n\nCheck the staff key (PARADISE_STAFF_KEY).",
        "receipt_thanks": "Thank you for your visit!",
    },
    "ar": {
        "app_title": "PARADISE RESTAURANT — مساحة الكاشير والإدارة",
        "brand_tagline": "نظام الكاشير وإدارة المطعم",
        "mode_local": "● قاعدة بيانات محلية SQLite",
        "mode_cloud": "● متصل بالسحابة Render",
        "btn_home": "🏠  الرئيسية",
        "btn_intro": "✨ العرض",
        "btn_calc_f2": "🧮 الآلة الحاسبة (F2)",
        "btn_fullscreen": "⛶ ملء الشاشة",
        "waiter_alert_prefix": "🚨 نداءات الطاولات المباشرة:",
        "resolve_btn": "تم ✓",

        "intro_sub": "تلمسان  •  فن الضيافة والتميز",
        "intro_role": "نظام الكاشير وإدارة المطعم",
        "intro_step_1": "تهيئة مساحة عمل بارادايس...",
        "intro_step_2": "تحميل قائمة الطعام والمخزون...",
        "intro_step_3": "ربط طاولات QR المباشرة...",
        "intro_step_4": "مرحباً بك — جاهز للخدمة",
        "intro_skip": "اضغط في أي مكان أو زر المسافة للدخول ←",

        "welcome_kicker": "مرحباً بك في مساحة عمل الكاشير",
        "welcome_heading": "PARADISE RESTAURANT",
        "welcome_sub": "اختر القسم المناسب أدناه لإدارة طلبات الكونتوار، متابعة الطاولات، المخزون، أو تعديل القائمة.",
        "stat_active_orders": "الطلبات الجارية",
        "stat_today_rev": "مداخيل اليوم",
        "stat_menu_items": "أطباق القائمة",
        "stat_low_stock": "تنبيهات المخزون",

        "card_pos_title": "طلب كونتوار جديد",
        "card_pos_desc": "إنشاء تذكرة جديدة للكونتوار أو الطاولات، التحصيل، وطباعة الوصل.",
        "card_pos_badge": "تذكرة جديدة ←",

        "card_live_title": "الطلبات المباشرة",
        "card_live_desc": "متابعة طلبات طاولات QR والكونتوار حسب مراحل التحضير في المطبخ.",
        "card_live_badge": "جارية",

        "card_stock_title": "إدارة المخزون",
        "card_stock_desc": "مراقبة كميات المواد الأولية، التعديل السريع، وتنبيهات النقص.",
        "card_stock_badge": "تنبيهات",

        "card_menu_title": "إدارة القائمة (المنيو)",
        "card_menu_desc": "إضافة أو حذف الأطباق، تعديل الأسعار، وتحديد الأطباق المتوفرة.",
        "card_menu_badge": "أطباق",

        "card_sales_title": "إدارة المبيعات",
        "card_sales_desc": "عرض رقم الأعمال، ترتيب الأطباق الأكثر مبيعاً، وتصدير السجل CSV.",
        "card_sales_badge": "التقارير ←",

        "card_calc_title": "الآلة الحاسبة والصرف",
        "card_calc_desc": "آلة حاسبة سريعة وحساب تلقائي للباقي بالدينار الجزائري.",
        "card_calc_badge": "فتح (F2) ←",

        "pos_catalog_title": "اختيار الأطباق",
        "search_dish": "ابحث عن طبق بالاسم...",
        "all_categories": "جميع الفئات",
        "ticket_title": "التذكرة الحالية",
        "btn_clear": "إفراغ التذكرة",
        "channel_counter": "🧾 طلب كونتوار (سفري / مباشر)",
        "channel_table": "🍽️ طاولة في الصالة (1–32)",
        "kitchen_note": "إضافة ملاحظة للمطبخ (بدون بصل، طهي جيد)...",
        "total_due": "المجموع للدفع",
        "btn_change": "💵 حساب الباقي",
        "btn_checkout": "✅ تحصيل وإرسال للمطبخ",
        "empty_ticket": "لا توجد أطباق في التذكرة.\nاضغط على أي طبق على اليسار للبدء.",
        "avail_yes": "متوفر",
        "avail_no": "نفد",

        "live_board_title": "متابعة الطلبات المباشرة (طاولات QR والكونتوار)",
        "lane_pending": "🟡  قيد الانتظار والتأكيد",
        "lane_preparing": "🔵  قيد التحضير في المطبخ",
        "lane_ready": "🟢  جاهزة للتقديم / الدفع",
        "btn_refresh": "🔄 تحديث",
        "st_pending": "قيد الانتظار",
        "st_preparing": "قيد التحضير",
        "st_ready": "جاهز",
        "st_paid": "مدفوع",
        "st_cancelled": "ملغى",
        "act_prepare": "👨‍🍳 بدء التحضير",
        "act_ready": "✅ جاهز",
        "act_pay": "💵 تحصيل",
        "act_receipt": "🖨️ وصل",
        "act_cancel": "إلغاء",

        "stock_title": "الجرد وإدارة المخزون",
        "kpi_stock_total": "مواد المخزون",
        "kpi_stock_low": "تنبيهات النقص",
        "kpi_stock_val": "القيمة التقديرية للمخزون",
        "search_stock": "بحث في المخزون...",
        "low_only": "عرض النواقص فقط",
        "btn_add_stock": "+ إضافة مادة جديدة",
        "col_item": "المادة",
        "col_cat": "الفئة",
        "col_qty": "الكمية الحالية",
        "col_min": "حد التنبيه",
        "col_cost": "سعر الوحدة",
        "col_adjust": "تعديل سريع",
        "col_actions": "إجراءات",

        "menu_title": "إدارة قائمة الطعام",
        "btn_add_dish": "+ إضافة طبق جديد",
        "col_dish": "اسم الطبق",
        "col_desc": "الوصف",
        "col_price": "السعر (دج)",
        "col_status": "التوفر",

        "sales_title": "تقارير وإدارة المبيعات",
        "period_today": "اليوم",
        "period_7d": "آخر 7 أيام",
        "period_all": "كل السجل",
        "src_all": "الكونتوار + طاولات QR",
        "src_counter": "الكونتوار فقط",
        "src_qr": "طاولات QR فقط",
        "btn_export_csv": "📥 تصدير CSV",
        "kpi_rev": "رقم الأعمال (المداخيل)",
        "kpi_orders": "الطلبات المؤكدة",
        "kpi_avg": "متوسط الفاتورة",
        "kpi_split": "الكونتوار / طاولات QR",
        "top_dishes": "🏆 الأطباق الأكثر مبيعاً",
        "sales_journal": "📜 سجل المبيعات المفصل",
        "col_time": "التاريخ / الوقت",
        "col_channel": "المصدر",
        "col_items": "الأطباق",
        "col_total": "المجموع",

        "calc_std_tab": "🧮 آلة حاسبة",
        "calc_change_tab": "💵 حساب الباقي (دج)",
        "order_amount": "مبلغ الطلب (دج)",
        "cash_given": "المبلغ المدفوع (دج)",
        "change_due": "الباقي للزبون",
        "missing_due": "المبلغ الناقص",
        "receipt_preview": "معاينة وصل الدفع",
        "btn_print": "🖨️ طباعة",
        "btn_close": "إغلاق",
        "btn_save": "حفظ",
        "btn_cancel": "إغلاق",
        "confirm_delete": "تأكيد الحذف النهائي؟",
        "btn_regen_qr": "🔐 إعادة توليد QR الطاولة",
        "regen_title": "إعادة توليد رمز QR لطاولة",
        "regen_desc": "يُبطل فوراً رمز QR القديم للطاولة المختارة (صورة، نسخة، مزحة من الخارج…) وينشئ رابطاً موقَّعاً جديداً. ثم اطبع البطاقة الجديدة.",
        "regen_table": "الطاولة:",
        "regen_btn": "إعادة توليد QR الطاولة",
        "regen_confirm": "إبطال رمز QR الحالي للطاولة {n}؟\nلن تعمل البطاقة المطبوعة القديمة بعد الآن.",
        "regen_done": "✅ الطاولة {n}: تمّ توليد رمز QR جديد.",
        "regen_env": "Render: للاحتفاظ بهذا التغيير بعد إعادة التشغيل اضبط PARADISE_TABLE_VERSIONS = {env}",
        "regen_fail": "فشلت إعادة التوليد: {err}",
        "btn_print_card": "🖨️ طباعة البطاقة",
        "btn_open_folder": "📂 مجلد QR",
        "order_refused": "رفض الخادم الطلب:\n{err}\n\nتحقّق من مفتاح الموظفين (PARADISE_STAFF_KEY).",
        "receipt_thanks": "شكراً لزيارتكم!",
    },
}


# ==============================================================================
# 2. CINEMATIC ENTRANCE OVERLAY (60 FPS QPAINTER + QPROPERTYANIMATION DISSOLVE)
# ==============================================================================
class CinematicEntranceOverlay(QWidget):
    finished = Signal()

    def __init__(self, get_tr_fn, parent=None):
        super().__init__(parent)
        self.tr_fn = get_tr_fn
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.opacity_effect = QGraphicsOpacityEffect(self)
        self.opacity_effect.setOpacity(1.0)
        self.setGraphicsEffect(self.opacity_effect)

        self.fade_anim = QPropertyAnimation(self.opacity_effect, b"opacity", self)
        self.fade_anim.setDuration(680)
        self.fade_anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.fade_anim.finished.connect(self._on_fade_out_done)

        self._elapsed_ms = 0
        self._total_ms = 2700
        self._closing = False

        rng = random.Random(42)
        self._particles = [
            {
                "x": rng.random(),
                "y": rng.random(),
                "r": rng.uniform(1.2, 3.2),
                "vy": rng.uniform(0.015, 0.045),
                "phase": rng.uniform(0, math.tau),
            }
            for _ in range(34)
        ]

        self._ticker = QTimer(self)
        self._ticker.setInterval(16)
        self._ticker.timeout.connect(self._on_tick)

    def start_sequence(self):
        self._elapsed_ms = 0
        self._closing = False
        self.fade_anim.stop()
        self.opacity_effect.setOpacity(1.0)
        if self.parentWidget():
            self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._ticker.start()

    def skip_immediately(self):
        if self._closing:
            return
        self._closing = True
        self._ticker.stop()
        self.fade_anim.stop()
        self.fade_anim.setDuration(360)
        self.fade_anim.setStartValue(self.opacity_effect.opacity())
        self.fade_anim.setEndValue(0.0)
        self.fade_anim.start()

    def _on_tick(self):
        self._elapsed_ms += 16
        if self._elapsed_ms >= self._total_ms and not self._closing:
            self._closing = True
            self._ticker.stop()
            self.fade_anim.setDuration(720)
            self.fade_anim.setStartValue(1.0)
            self.fade_anim.setEndValue(0.0)
            self.fade_anim.start()
        self.update()

    def _on_fade_out_done(self):
        self.hide()
        self.finished.emit()

    def mousePressEvent(self, event):
        self.skip_immediately()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Escape):
            self.skip_immediately()
        else:
            super().keyPressEvent(event)

    @staticmethod
    def _ease_out_cubic(t: float) -> float:
        t = max(0.0, min(1.0, t))
        return 1.0 - pow(1.0 - t, 3.0)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())
        cx, cy = w * 0.5, h * 0.44
        t_sec = self._elapsed_ms / 1000.0
        progress = min(1.0, self._elapsed_ms / float(self._total_ms))

        # 1. Deep Obsidian-Emerald Cinematic Backdrop + Breathing Radial Spotlight
        spot_radius = max(w, h) * (0.48 + 0.08 * self._ease_out_cubic(min(1.0, t_sec / 1.2)))
        bg_grad = QRadialGradient(QPointF(cx, cy), spot_radius)
        bg_grad.setColorAt(0.0, QColor("#1b2e28"))
        bg_grad.setColorAt(0.45, QColor("#101b18"))
        bg_grad.setColorAt(1.0, QColor("#080d0b"))
        p.fillRect(self.rect(), QBrush(bg_grad))

        frame_alpha = int(95 * self._ease_out_cubic(min(1.0, t_sec / 0.8)))
        p.setPen(QPen(QColor(212, 176, 106, frame_alpha), 1.5))
        p.drawRoundedRect(QRectF(22, 22, max(10.0, w - 44), max(10.0, h - 44)), 20, 20)

        # 2. Floating Golden Ambient Dust Motes
        p.setPen(Qt.PenStyle.NoPen)
        for pt in self._particles:
            py = ((pt["y"] - t_sec * pt["vy"]) % 1.0) * h
            px = pt["x"] * w + math.sin(t_sec * 1.6 + pt["phase"]) * 14.0
            twinkle = 0.35 + 0.65 * (0.5 + 0.5 * math.sin(t_sec * 2.5 + pt["phase"]))
            alpha = int(110 * twinkle * min(1.0, t_sec / 0.6))
            p.setBrush(QColor(235, 208, 148, alpha))
            p.drawEllipse(QPointF(px, py), pt["r"], pt["r"])

        # 3. Rotating Concentric Filigree Rings & Paradise 'P' Monogram Crest
        crest_t = self._ease_out_cubic(min(1.0, t_sec / 0.95))
        crest_radius = 58.0 * (0.65 + 0.35 * crest_t)
        crest_alpha = int(255 * crest_t)

        p.save()
        p.translate(cx, cy - 58.0)
        p.rotate(t_sec * 18.0)
        outer_pen = QPen(QColor(212, 176, 106, int(130 * crest_t)), 1.6, Qt.PenStyle.DashLine)
        p.setPen(outer_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        r_out = crest_radius + 16.0
        p.drawEllipse(QRectF(-r_out, -r_out, r_out * 2, r_out * 2))
        p.restore()

        p.save()
        p.translate(cx, cy - 58.0)
        p.rotate(-t_sec * 26.0)
        inner_pen = QPen(QColor(235, 208, 148, int(90 * crest_t)), 1.0, Qt.PenStyle.DotLine)
        p.setPen(inner_pen)
        r_in = crest_radius + 8.0
        p.drawEllipse(QRectF(-r_in, -r_in, r_in * 2, r_in * 2))
        p.restore()

        crest_rect = QRectF(cx - crest_radius, (cy - 58.0) - crest_radius, crest_radius * 2, crest_radius * 2)
        disc_grad = QRadialGradient(QPointF(cx, cy - 72.0), crest_radius * 1.4)
        disc_grad.setColorAt(0.0, QColor(36, 56, 49, crest_alpha))
        disc_grad.setColorAt(1.0, QColor(17, 26, 23, crest_alpha))
        p.setBrush(QBrush(disc_grad))
        p.setPen(QPen(QColor(212, 176, 106, crest_alpha), 2.5))
        p.drawEllipse(crest_rect)

        if 0.50 <= t_sec <= 1.65:
            sh_p = (t_sec - 0.50) / 1.15
            sweep_x = (cx - crest_radius * 1.4) + sh_p * (crest_radius * 2.8)
            sh_grad = QLinearGradient(sweep_x - 24, cy - 110, sweep_x + 24, cy - 10)
            sh_grad.setColorAt(0.0, QColor(255, 245, 210, 0))
            sh_grad.setColorAt(0.5, QColor(255, 245, 210, 125))
            sh_grad.setColorAt(1.0, QColor(255, 245, 210, 0))
            p.setBrush(QBrush(sh_grad))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(crest_rect)

        if os.path.exists(CREST_SVG_PATH):
            if not hasattr(self, "_crest_renderer"):
                self._crest_renderer = QSvgRenderer(CREST_SVG_PATH)
            ch = crest_radius * 1.45
            cw = ch * 200 / 240
            p.save()
            p.setOpacity(crest_alpha / 255.0)
            self._crest_renderer.render(p, QRectF(cx - cw / 2, (cy - 58.0) - ch / 2 - 2, cw, ch))
            p.restore()
        else:
            p.setPen(QColor(235, 208, 148, crest_alpha))
            p.setFont(QFont("DejaVu Serif", 42, QFont.Weight.Bold))
            p.drawText(crest_rect, Qt.AlignmentFlag.AlignCenter, "P")

        # 4. Title & Subtitle Staggered Reveal
        title_t = self._ease_out_cubic(max(0.0, (t_sec - 0.35) / 0.85))
        title_y_offset = (1.0 - title_t) * 18.0
        title_alpha = int(255 * title_t)

        title_font = QFont("DejaVu Serif", 28, QFont.Weight.Bold)
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4.5)
        p.setFont(title_font)
        p.setPen(QColor(244, 241, 234, title_alpha))
        p.drawText(
            QRectF(0, cy + 22 + title_y_offset, w, 48),
            Qt.AlignmentFlag.AlignCenter,
            "PARADISE RESTAURANT",
        )

        line_t = self._ease_out_cubic(max(0.0, (t_sec - 0.55) / 0.80))
        half_line = 190.0 * line_t
        if half_line > 2.0:
            line_y = cy + 78
            line_grad = QLinearGradient(cx - half_line, line_y, cx + half_line, line_y)
            line_grad.setColorAt(0.0, QColor(212, 176, 106, 0))
            line_grad.setColorAt(0.25, QColor(212, 176, 106, 220))
            line_grad.setColorAt(0.5, QColor(255, 238, 190, 255))
            line_grad.setColorAt(0.75, QColor(212, 176, 106, 220))
            line_grad.setColorAt(1.0, QColor(212, 176, 106, 0))
            p.setPen(QPen(QBrush(line_grad), 2.0))
            p.drawLine(QPointF(cx - half_line, line_y), QPointF(cx + half_line, line_y))

        sub_t = self._ease_out_cubic(max(0.0, (t_sec - 0.70) / 0.80))
        sub_alpha = int(235 * sub_t)
        sub_font = QFont("DejaVu Sans", 11, QFont.Weight.Bold)
        sub_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.5)
        p.setFont(sub_font)
        p.setPen(QColor(212, 176, 106, sub_alpha))
        p.drawText(
            QRectF(0, cy + 90, w, 28),
            Qt.AlignmentFlag.AlignCenter,
            self.tr_fn("intro_sub"),
        )

        role_font = QFont("DejaVu Sans", 10, QFont.Weight.Normal)
        role_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        p.setFont(role_font)
        p.setPen(QColor(180, 192, 188, int(200 * sub_t)))
        p.drawText(
            QRectF(0, cy + 118, w, 24),
            Qt.AlignmentFlag.AlignCenter,
            self.tr_fn("intro_role"),
        )

        # 5. Sleek Champagne-Gold Loading Progress Bar & Status Step
        bar_w = min(380.0, w * 0.55)
        bar_h = 5.0
        bar_x = cx - bar_w * 0.5
        bar_y = cy + 168.0
        bar_alpha = int(230 * self._ease_out_cubic(max(0.0, (t_sec - 0.4) / 0.6)))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, int(28 * (bar_alpha / 255.0))))
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2.5, 2.5)

        fill_w = bar_w * self._ease_out_cubic(progress)
        if fill_w > 1.0:
            fill_grad = QLinearGradient(bar_x, bar_y, bar_x + bar_w, bar_y)
            fill_grad.setColorAt(0.0, QColor(184, 146, 74, bar_alpha))
            fill_grad.setColorAt(0.6, QColor(235, 208, 148, bar_alpha))
            fill_grad.setColorAt(1.0, QColor(255, 244, 214, bar_alpha))
            p.setBrush(QBrush(fill_grad))
            p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 2.5, 2.5)

        if progress < 0.30:
            step_key = "intro_step_1"
        elif progress < 0.62:
            step_key = "intro_step_2"
        elif progress < 0.88:
            step_key = "intro_step_3"
        else:
            step_key = "intro_step_4"

        step_font = QFont("DejaVu Sans", 10)
        p.setFont(step_font)
        p.setPen(QColor(180, 192, 188, bar_alpha))
        p.drawText(QRectF(0, bar_y + 12, w, 24), Qt.AlignmentFlag.AlignCenter, self.tr_fn(step_key))

        p.setPen(QColor(124, 140, 135, int(170 * sub_t)))
        p.drawText(QRectF(0, h - 54, w, 24), Qt.AlignmentFlag.AlignCenter, self.tr_fn("intro_skip"))


# ==============================================================================
# 3. DATA ACCESS LAYER (DIRECT LOCAL SQLITE + OPTIONAL CLOUD REST API)
# ==============================================================================
class POSDataStore:
    def __init__(self, cloud_url: str | None = None, staff_key: str | None = None):
        self.cloud_url = cloud_url.rstrip("/") if cloud_url else None
        # Cashier requests prove they come from staff (customers need a signed table token instead).
        self.staff_key = staff_key or os.environ.get("PARADISE_STAFF_KEY") or ts.staff_key()
        if not self.cloud_url:
            self._init_local_db()

    def _connect(self):
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_local_db(self):
        conn = self._connect()
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS menu_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT DEFAULT '',
                price TEXT NOT NULL,
                image_url TEXT DEFAULT '',
                available INTEGER DEFAULT 1
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_number INTEGER NOT NULL,
                items TEXT NOT NULL,
                total_price REAL NOT NULL,
                notes TEXT DEFAULT '',
                status TEXT DEFAULT 'pending',
                created_at TEXT NOT NULL
            )
        """)
        cols = [r[1] for r in cur.execute("PRAGMA table_info(orders)").fetchall()]
        if "order_type" not in cols:
            cur.execute("ALTER TABLE orders ADD COLUMN order_type TEXT DEFAULT 'qr_table'")
        if "payment_method" not in cols:
            cur.execute("ALTER TABLE orders ADD COLUMN payment_method TEXT DEFAULT 'cash'")

        cur.execute("""
            CREATE TABLE IF NOT EXISTS table_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_number INTEGER NOT NULL,
                message TEXT NOT NULL,
                resolved INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS stock_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'Ingrédients',
                quantity REAL NOT NULL DEFAULT 0,
                unit TEXT NOT NULL DEFAULT 'unités',
                min_threshold REAL NOT NULL DEFAULT 5,
                unit_cost REAL NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            )
        """)
        conn.commit()

        if cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == 0:
            seeded = False
            try:
                if BASE_DIR not in sys.path:
                    sys.path.insert(0, BASE_DIR)
                from seed_menu import FULL_PARADISE_MENU
                for cat, name, desc, price in FULL_PARADISE_MENU:
                    cur.execute(
                        "INSERT INTO menu_items (category, name, description, price, available) VALUES (?, ?, ?, ?, 1)",
                        (cat, name, desc, price),
                    )
                seeded = True
            except Exception:
                pass

            if not seeded:
                starter_menu = [
                    ("Burgers", "Burger Paradise Classic", "Steak haché frais, cheddar, sauce maison, frites", "550 DA"),
                    ("Burgers", "Burger Double Smash", "Double steak, double cheddar, oignons caramélisés", "750 DA"),
                    ("Tacos", "Tacos Poulet Sauce Fromagère", "Escalope marinée, frites, sauce fromagère maison", "600 DA"),
                    ("Tacos", "Tacos Mixte XL", "Poulet + viande hachée, double fromage, frites", "800 DA"),
                    ("Pizzas", "Pizza Margherita", "Sauce tomate, mozzarella, basilic frais", "650 DA"),
                    ("Pizzas", "Pizza 4 Fromages", "Mozzarella, gouda, gruyère, roquefort", "950 DA"),
                    ("Plats", "Escalope Grillée", "Escalope de poulet grillée, riz safrané, légumes", "850 DA"),
                    ("Boissons", "Coca-Cola 33cl", "Canette fraîche", "120 DA"),
                    ("Boissons", "Eau Minérale 1.5L", "Bouteille fraîche", "80 DA"),
                ]
                for cat, name, desc, price in starter_menu:
                    cur.execute(
                        "INSERT INTO menu_items (category, name, description, price, available) VALUES (?, ?, ?, ?, 1)",
                        (cat, name, desc, price),
                    )
            conn.commit()

        if cur.execute("SELECT COUNT(*) FROM stock_items").fetchone()[0] == 0:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            starter_stock = [
                ("Pain Burger Brioché", "Boulangerie", 45, "pièces", 15, 45),
                ("Viande Hachée Boeuf", "Viandes & Volailles", 12.5, "kg", 4, 1850),
                ("Escalope de Poulet", "Viandes & Volailles", 18.0, "kg", 5, 880),
                ("Fromage Mozzarella", "Produits Laitiers", 6.0, "kg", 3, 1250),
                ("Galettes Tortilla Tacos", "Boulangerie", 60, "pièces", 20, 35),
                ("Frites Surgelées", "Épicerie & Frais", 25.0, "kg", 8, 320),
                ("Coca-Cola 33cl", "Boissons", 48, "canettes", 12, 85),
                ("Eau Minérale 1.5L", "Boissons", 36, "bouteilles", 10, 40),
                ("Sauce Fromagère Maison", "Sauces", 4.5, "L", 2, 450),
                ("Boîtes Emballage Emporter", "Emballages", 80, "unités", 25, 30),
            ]
            for row in starter_stock:
                cur.execute(
                    """INSERT INTO stock_items (name, category, quantity, unit, min_threshold, unit_cost, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (*row, now),
                )
            conn.commit()
        conn.close()

    def _http_json(self, path: str, method: str = "GET", payload: dict | None = None):
        url = f"{self.cloud_url}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"Content-Type": "application/json"} if payload is not None else {}
        if self.staff_key:
            headers["X-Staff-Key"] = self.staff_key
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            raise RuntimeError(f"HTTP {e.code} {detail}") from e

    # ---- signed table QR codes ----
    def public_base_url(self) -> str:
        return self.cloud_url or ts.PUBLIC_BASE_URL

    def regenerate_table(self, table: int) -> dict:
        """Invalidate a table's QR code and return its new signed URL."""
        if self.cloud_url:
            res = self._http_json(f"/api/admin/tables/{table}/regenerate", "POST")
            ts.set_version(table, int(res["version"]))  # keep the local QR generator in step
            return res
        version = ts.rotate(table)
        return {
            "table": table,
            "version": version,
            "url": ts.table_url(table),
            "versions_env": ts.versions_env_string(),
        }

    def get_menu(self) -> list[dict]:
        if self.cloud_url:
            return self._http_json("/api/menu")
        conn = self._connect()
        rows = conn.execute("SELECT * FROM menu_items ORDER BY category, id").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def add_menu_item(self, category: str, name: str, description: str, price: str, available: int):
        if self.cloud_url:
            return self._http_json("/api/menu", "POST", {
                "category": category, "name": name, "description": description, "price": price, "available": available
            })
        conn = self._connect()
        conn.execute(
            "INSERT INTO menu_items (category, name, description, price, available) VALUES (?, ?, ?, ?, ?)",
            (category, name, description, price, available),
        )
        conn.commit()
        conn.close()

    def update_menu_item(self, item_id: int, category: str, name: str, description: str, price: str, available: int):
        if self.cloud_url:
            return self._http_json(f"/api/menu/{item_id}", "PUT", {
                "category": category, "name": name, "description": description, "price": price, "available": available
            })
        conn = self._connect()
        conn.execute(
            "UPDATE menu_items SET category=?, name=?, description=?, price=?, available=? WHERE id=?",
            (category, name, description, price, available, item_id),
        )
        conn.commit()
        conn.close()

    def toggle_menu_available(self, item_id: int):
        if self.cloud_url:
            return self._http_json(f"/api/menu/{item_id}/toggle", "PATCH")
        conn = self._connect()
        row = conn.execute("SELECT available FROM menu_items WHERE id=?", (item_id,)).fetchone()
        if row:
            new_v = 0 if row["available"] else 1
            conn.execute("UPDATE menu_items SET available=? WHERE id=?", (new_v, item_id))
            conn.commit()
        conn.close()

    def delete_menu_item(self, item_id: int):
        if self.cloud_url:
            return self._http_json(f"/api/menu/{item_id}", "DELETE")
        conn = self._connect()
        conn.execute("DELETE FROM menu_items WHERE id=?", (item_id,))
        conn.commit()
        conn.close()

    def get_orders(self) -> list[dict]:
        if self.cloud_url:
            return self._http_json("/api/orders")
        conn = self._connect()
        rows = conn.execute("SELECT * FROM orders ORDER BY id DESC").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def create_order(self, table_number: int, items: str, total_price: float, notes: str, order_type: str) -> dict:
        if self.cloud_url:
            return self._http_json("/api/orders", "POST", {
                "table_number": table_number,
                "items": items,
                "total_price": total_price,
                "notes": notes,
                "order_type": order_type,
                "payment_method": "cash",
                "status": "preparing",
            })
        conn = self._connect()
        cur = conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        cur.execute(
            """INSERT INTO orders (table_number, items, total_price, notes, status, created_at, order_type, payment_method)
               VALUES (?, ?, ?, ?, 'preparing', ?, ?, 'cash')""",
            (table_number, items, total_price, notes, now, order_type),
        )
        oid = cur.lastrowid
        conn.commit()
        conn.close()
        return {"order_id": oid, "created_at": now}

    def update_order_status(self, order_id: int, status: str):
        if self.cloud_url:
            return self._http_json(f"/api/orders/{order_id}/status", "POST", {"status": status})
        conn = self._connect()
        conn.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
        conn.commit()
        conn.close()

    def get_stock(self) -> list[dict]:
        if self.cloud_url:
            return self._http_json("/api/stock")
        conn = self._connect()
        rows = conn.execute(
            "SELECT * FROM stock_items ORDER BY (quantity <= min_threshold) DESC, category ASC, name ASC"
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def adjust_stock(self, stock_id: int, delta: float):
        if self.cloud_url:
            return self._http_json(f"/api/stock/{stock_id}/adjust", "POST", {"delta": delta})
        conn = self._connect()
        row = conn.execute("SELECT quantity FROM stock_items WHERE id=?", (stock_id,)).fetchone()
        if row:
            new_q = max(0.0, round(float(row["quantity"]) + float(delta), 3))
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            conn.execute("UPDATE stock_items SET quantity=?, updated_at=? WHERE id=?", (new_q, now, stock_id))
            conn.commit()
        conn.close()

    def save_stock_item(self, stock_id: int | None, name: str, category: str, quantity: float, unit: str, min_th: float, cost: float):
        if self.cloud_url:
            payload = {
                "name": name, "category": category, "quantity": quantity,
                "unit": unit, "min_threshold": min_th, "unit_cost": cost,
            }
            if stock_id:
                return self._http_json(f"/api/stock/{stock_id}", "PUT", payload)
            return self._http_json("/api/stock", "POST", payload)
        conn = self._connect()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if stock_id:
            conn.execute(
                """UPDATE stock_items SET name=?, category=?, quantity=?, unit=?, min_threshold=?, unit_cost=?, updated_at=?
                   WHERE id=?""",
                (name, category, quantity, unit, min_th, cost, now, stock_id),
            )
        else:
            conn.execute(
                """INSERT INTO stock_items (name, category, quantity, unit, min_threshold, unit_cost, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (name, category, quantity, unit, min_th, cost, now),
            )
        conn.commit()
        conn.close()

    def delete_stock_item(self, stock_id: int):
        if self.cloud_url:
            return self._http_json(f"/api/stock/{stock_id}", "DELETE")
        conn = self._connect()
        conn.execute("DELETE FROM stock_items WHERE id=?", (stock_id,))
        conn.commit()
        conn.close()

    def get_alerts(self) -> list[dict]:
        if self.cloud_url:
            return self._http_json("/api/alerts")
        conn = self._connect()
        rows = conn.execute("SELECT * FROM table_alerts WHERE resolved = 0 ORDER BY id DESC").fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def resolve_alert(self, alert_id: int):
        if self.cloud_url:
            return self._http_json(f"/api/alerts/{alert_id}/resolve", "POST")
        conn = self._connect()
        conn.execute("UPDATE table_alerts SET resolved = 1 WHERE id=?", (alert_id,))
        conn.commit()
        conn.close()


# ==============================================================================
# 4. BACKGROUND SYNC WORKER THREAD
# ==============================================================================
class LiveSyncWorker(QThread):
    data_synced = Signal(list, list)

    def __init__(self, store: POSDataStore):
        super().__init__()
        self.store = store
        self._running = True

    def run(self):
        while self._running:
            try:
                orders = self.store.get_orders()
                alerts = self.store.get_alerts()
                self.data_synced.emit(orders, alerts)
            except Exception:
                pass
            for _ in range(40):
                if not self._running:
                    break
                self.msleep(100)

    def stop(self):
        self._running = False
        self.wait(1000)


# ==============================================================================
# 5. TACTILE CALCULATOR & ALGERIAN DINAR CHANGE WIDGET
# ==============================================================================
class TactileCalculatorWidget(QWidget):
    def __init__(self, get_tr_fn, initial_total: float = 0.0, parent=None):
        super().__init__(parent)
        self.tr_fn = get_tr_fn
        self.order_total = initial_total
        self.expr = ""
        self.display_val = "0"
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(10)
        self.btn_mode_std = QPushButton()
        self.btn_mode_chg = QPushButton()
        self.btn_mode_std.setCheckable(True)
        self.btn_mode_chg.setCheckable(True)
        self.btn_mode_std.setChecked(True)
        self.btn_mode_std.setMinimumHeight(44)
        self.btn_mode_chg.setMinimumHeight(44)
        self.btn_mode_std.clicked.connect(lambda: self.switch_mode(0))
        self.btn_mode_chg.clicked.connect(lambda: self.switch_mode(1))
        mode_row.addWidget(self.btn_mode_std)
        mode_row.addWidget(self.btn_mode_chg)
        root.addLayout(mode_row)

        self.stack = QStackedWidget()
        root.addWidget(self.stack)

        std_page = QWidget()
        std_lay = QVBoxLayout(std_page)
        std_lay.setContentsMargins(0, 0, 0, 0)
        std_lay.setSpacing(10)

        screen_box = QFrame()
        screen_box.setObjectName("CalcScreen")
        scr_lay = QVBoxLayout(screen_box)
        self.lbl_expr = QLabel(" ")
        self.lbl_expr.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_expr.setStyleSheet("color: #7c8c87; font-size: 14px;")
        self.lbl_disp = QLabel("0")
        self.lbl_disp.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_disp.setStyleSheet("color: #ebd094; font-size: 36px; font-weight: 800;")
        scr_lay.addWidget(self.lbl_expr)
        scr_lay.addWidget(self.lbl_disp)
        std_lay.addWidget(screen_box)

        grid = QGridLayout()
        grid.setSpacing(9)
        keys = [
            ("C", 0, 0, "clr"), ("⌫", 0, 1, "op"), ("%", 0, 2, "op"), ("÷", 0, 3, "op"),
            ("7", 1, 0, "num"), ("8", 1, 1, "num"), ("9", 1, 2, "num"), ("×", 1, 3, "op"),
            ("4", 2, 0, "num"), ("5", 2, 1, "num"), ("6", 2, 2, "num"), ("−", 2, 3, "op"),
            ("1", 3, 0, "num"), ("2", 3, 1, "num"), ("3", 3, 2, "num"), ("+", 3, 3, "op"),
            ("0", 4, 0, "num"), ("00", 4, 1, "num"), (".", 4, 2, "num"), ("=", 4, 3, "eq"),
        ]
        for label, r, c, kind in keys:
            btn = QPushButton(label)
            btn.setMinimumHeight(58)
            btn.setProperty("calcRole", kind)
            btn.clicked.connect(lambda _, k=label: self.on_key(k))
            grid.addWidget(btn, r, c)
        std_lay.addLayout(grid)
        self.stack.addWidget(std_page)

        chg_page = QWidget()
        chg_lay = QVBoxLayout(chg_page)
        chg_lay.setContentsMargins(0, 0, 0, 0)
        chg_lay.setSpacing(12)

        self.lbl_ord_amt = QLabel()
        self.lbl_ord_amt.setStyleSheet("font-weight: 700; color: #b4c0bc;")
        self.spin_ord_total = QDoubleSpinBox()
        self.spin_ord_total.setRange(0, 1000000)
        self.spin_ord_total.setDecimals(0)
        self.spin_ord_total.setSuffix(" DA")
        self.spin_ord_total.setValue(self.order_total)
        self.spin_ord_total.setMinimumHeight(46)
        self.spin_ord_total.valueChanged.connect(self._recalc_change)

        self.lbl_cash_given = QLabel()
        self.lbl_cash_given.setStyleSheet("font-weight: 700; color: #b4c0bc;")
        self.spin_cash_given = QDoubleSpinBox()
        self.spin_cash_given.setRange(0, 1000000)
        self.spin_cash_given.setDecimals(0)
        self.spin_cash_given.setSuffix(" DA")
        self.spin_cash_given.setValue(0)
        self.spin_cash_given.setMinimumHeight(46)
        self.spin_cash_given.valueChanged.connect(self._recalc_change)

        chg_lay.addWidget(self.lbl_ord_amt)
        chg_lay.addWidget(self.spin_ord_total)
        chg_lay.addWidget(self.lbl_cash_given)
        chg_lay.addWidget(self.spin_cash_given)

        notes_grid = QGridLayout()
        notes_grid.setSpacing(8)
        for idx, amt in enumerate([200, 500, 1000, 2000, 5000]):
            b = QPushButton(f"+{amt} DA")
            b.setMinimumHeight(46)
            b.clicked.connect(lambda _, a=amt: self.spin_cash_given.setValue(self.spin_cash_given.value() + a))
            notes_grid.addWidget(b, idx // 3, idx % 3)

        btn_exact = QPushButton("Exact")
        btn_exact.setMinimumHeight(46)
        btn_exact.setObjectName("EmeraldBtn")
        btn_exact.clicked.connect(lambda: self.spin_cash_given.setValue(self.spin_ord_total.value()))
        notes_grid.addWidget(btn_exact, 1, 2)
        chg_lay.addLayout(notes_grid)

        res_box = QFrame()
        res_box.setObjectName("CalcScreen")
        res_lay = QVBoxLayout(res_box)
        self.lbl_chg_title = QLabel()
        self.lbl_chg_title.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_chg_val = QLabel("0 DA")
        self.lbl_chg_val.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.lbl_chg_val.setStyleSheet("color: #2ecc71; font-size: 34px; font-weight: 800;")
        res_lay.addWidget(self.lbl_chg_title)
        res_lay.addWidget(self.lbl_chg_val)
        chg_lay.addWidget(res_box)

        self.btn_reset_chg = QPushButton()
        self.btn_reset_chg.setObjectName("CrimsonBtn")
        self.btn_reset_chg.setMinimumHeight(44)
        self.btn_reset_chg.clicked.connect(lambda: self.spin_cash_given.setValue(0))
        chg_lay.addWidget(self.btn_reset_chg)
        chg_lay.addStretch()

        self.stack.addWidget(chg_page)
        self.retranslate()
        self._recalc_change()

    def switch_mode(self, idx: int):
        self.stack.setCurrentIndex(idx)
        self.btn_mode_std.setChecked(idx == 0)
        self.btn_mode_chg.setChecked(idx == 1)

    def set_order_total(self, total: float, open_change_tab: bool = False):
        self.spin_ord_total.setValue(total)
        if open_change_tab:
            self.switch_mode(1)

    def on_key(self, k: str):
        if k == "C":
            self.expr = ""
            self.display_val = "0"
        elif k == "⌫":
            self.display_val = self.display_val[:-1] if len(self.display_val) > 1 else "0"
        elif k == "=":
            try:
                clean = (
                    self.display_val.replace("×", "*")
                    .replace("÷", "/")
                    .replace("−", "-")
                    .replace("%", "/100")
                )
                if re.fullmatch(r"[0-9+\-*/.() ]+", clean):
                    val = eval(clean, {"__builtins__": None}, {})
                    self.expr = f"{self.display_val} ="
                    self.display_val = str(round(float(val), 3)).rstrip("0").rstrip(".") or "0"
            except Exception:
                self.display_val = "Erreur"
        else:
            if self.display_val in ("0", "Erreur") and k not in (".", "+", "−", "×", "÷", "%"):
                self.display_val = k
            else:
                self.display_val += k
        self.lbl_expr.setText(self.expr or " ")
        self.lbl_disp.setText(self.display_val)

    def _recalc_change(self):
        due = self.spin_ord_total.value()
        given = self.spin_cash_given.value()
        diff = given - due
        if given > 0 and diff >= 0:
            self.lbl_chg_title.setText(self.tr_fn("change_due"))
            self.lbl_chg_val.setStyleSheet("color: #2ecc71; font-size: 34px; font-weight: 800;")
            self.lbl_chg_val.setText(f"{int(round(diff)):,} DA".replace(",", " "))
        else:
            self.lbl_chg_title.setText(self.tr_fn("missing_due"))
            self.lbl_chg_val.setStyleSheet("color: #f39c12; font-size: 34px; font-weight: 800;")
            self.lbl_chg_val.setText(f"{int(round(abs(diff))):,} DA".replace(",", " "))

    def retranslate(self):
        self.btn_mode_std.setText(self.tr_fn("calc_std_tab"))
        self.btn_mode_chg.setText(self.tr_fn("calc_change_tab"))
        self.lbl_ord_amt.setText(self.tr_fn("order_amount"))
        self.lbl_cash_given.setText(self.tr_fn("cash_given"))
        self.btn_reset_chg.setText(self.tr_fn("btn_clear"))
        self._recalc_change()


# ==============================================================================
# 6. SPATIAL WELCOME HUB LAUNCHER CARD WIDGET
# ==============================================================================
class HubChoiceCard(QPushButton):
    def __init__(self, icon_char: str, parent=None):
        super().__init__(parent)
        self.setObjectName("HubCard")
        self.setMinimumHeight(185)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 22)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.lbl_icon = QLabel(icon_char)
        self.lbl_icon.setStyleSheet("font-size: 34px; background: transparent;")
        self.lbl_badge = QLabel()
        self.lbl_badge.setObjectName("HubCardBadge")
        top.addWidget(self.lbl_icon)
        top.addStretch()
        top.addWidget(self.lbl_badge)
        lay.addLayout(top)

        self.lbl_title = QLabel()
        self.lbl_title.setStyleSheet("font-size: 19px; font-weight: 800; color: #ebd094; background: transparent;")
        lay.addWidget(self.lbl_title)

        self.lbl_desc = QLabel()
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setStyleSheet("font-size: 13px; color: #b4c0bc; line-height: 1.4; background: transparent;")
        lay.addWidget(self.lbl_desc)
        lay.addStretch()

    def set_content(self, title: str, desc: str, badge: str, warn: bool = False):
        self.lbl_title.setText(title)
        self.lbl_desc.setText(desc)
        self.lbl_badge.setText(badge)
        if warn:
            self.lbl_badge.setStyleSheet(
                "background: rgba(231, 76, 60, 0.22); color: #ff7b6b; border: 1px solid rgba(231, 76, 60, 0.5);"
                "border-radius: 12px; padding: 4px 12px; font-size: 12px; font-weight: 800;"
            )
        else:
            self.lbl_badge.setStyleSheet(
                "background: rgba(212, 176, 106, 0.16); color: #ebd094; border: 1px solid rgba(212, 176, 106, 0.35);"
                "border-radius: 12px; padding: 4px 12px; font-size: 12px; font-weight: 800;"
            )


# ==============================================================================
# 7. MAIN NATIVE PYQT/PYSIDE6 POS WORKSTATION WINDOW
# ==============================================================================
class ParadisePOSMainWindow(QMainWindow):
    def __init__(self, store: POSDataStore, play_intro: bool = True):
        super().__init__()
        self.store = store
        self.lang = "fr"
        self.menu_items: list[dict] = []
        self.orders_list: list[dict] = []
        self.stock_items: list[dict] = []
        self.alerts_list: list[dict] = []
        self.cart: list[dict] = []
        self.selected_cat = "ALL"
        self.last_known_order_id = 0
        self.last_known_alert_id = 0
        self._seen_card_ids: set[int] = set()
        self._fresh_until: dict[int, float] = {}
        self._card_anims: list = []
        self._lanes_rendered_once = False
        self.chime = BellChime(self)

        self.setMinimumSize(1160, 740)
        if os.path.exists(ICON_PATH):
            self.setWindowIcon(QIcon(ICON_PATH))

        self._build_ui()
        self._apply_paradise_qss()
        self.set_language("fr")

        self.reload_menu()
        self.reload_stock()
        self.on_live_data_synced(self.store.get_orders(), self.store.get_alerts(), initial=True)

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._update_clock)
        self.clock_timer.start(1000)
        self._update_clock()

        self.sync_worker = LiveSyncWorker(self.store)
        self.sync_worker.data_synced.connect(lambda o, a: self.on_live_data_synced(o, a, initial=False))
        self.sync_worker.start()

        QShortcut(QKeySequence("F2"), self, self.open_floating_calculator)
        QShortcut(QKeySequence("F11"), self, self.toggle_fullscreen)
        QShortcut(QKeySequence("Escape"), self, lambda: self.navigate_to(0))

        self.cinematic_overlay = CinematicEntranceOverlay(self.tr_text, self.centralWidget())
        if play_intro:
            QTimer.singleShot(40, self.cinematic_overlay.start_sequence)
        else:
            self.cinematic_overlay.hide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "cinematic_overlay") and self.centralWidget():
            self.cinematic_overlay.setGeometry(self.centralWidget().rect())

    def replay_cinematic_entrance(self):
        self.navigate_to(0)
        self.cinematic_overlay.start_sequence()

    def tr_text(self, key: str) -> str:
        return I18N.get(self.lang, I18N["fr"]).get(key, key)

    @staticmethod
    def parse_price(val) -> float:
        if isinstance(val, (int, float)):
            return float(val)
        cleaned = re.sub(r"[^\d.]", "", str(val or "0"))
        return float(cleaned) if cleaned else 0.0

    @staticmethod
    def fmt_da(val: float) -> str:
        return f"{int(round(val)):,} DA".replace(",", " ")

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_vbox = QVBoxLayout(central)
        root_vbox.setContentsMargins(0, 0, 0, 0)
        root_vbox.setSpacing(0)

        topbar = QFrame()
        topbar.setObjectName("TopBar")
        topbar.setFixedHeight(68)
        top_lay = QHBoxLayout(topbar)
        top_lay.setContentsMargins(24, 10, 24, 10)
        top_lay.setSpacing(12)

        self.btn_home = QPushButton()
        self.btn_home.setObjectName("HomeNavBtn")
        self.btn_home.setMinimumHeight(42)
        self.btn_home.clicked.connect(lambda: self.navigate_to(0))
        top_lay.addWidget(self.btn_home)

        emblem = QLabel()
        emblem.setObjectName("BrandCrest")
        emblem.setFixedSize(40, 48)
        emblem.setAlignment(Qt.AlignmentFlag.AlignCenter)
        emblem.setPixmap(crest_pixmap(46))

        brand_col = QVBoxLayout()
        brand_col.setSpacing(1)
        lbl_b = QLabel("PARADISE RESTAURANT")
        lbl_b.setObjectName("BrandTitle")
        self.lbl_tagline = QLabel()
        self.lbl_tagline.setObjectName("BrandSub")
        brand_col.addWidget(lbl_b)
        brand_col.addWidget(self.lbl_tagline)

        top_lay.addWidget(emblem)
        top_lay.addLayout(brand_col)
        top_lay.addStretch()

        self.lbl_mode_badge = QLabel()
        self.lbl_mode_badge.setObjectName("StatusPill")
        top_lay.addWidget(self.lbl_mode_badge)

        self.lbl_clock = QLabel("--:--:--")
        self.lbl_clock.setObjectName("StatusPill")
        top_lay.addWidget(self.lbl_clock)

        self.btn_intro = QPushButton()
        self.btn_intro.setMinimumHeight(40)
        self.btn_intro.clicked.connect(self.replay_cinematic_entrance)
        top_lay.addWidget(self.btn_intro)

        self.btn_regen_qr = QPushButton()
        self.btn_regen_qr.setObjectName("QrBtn")
        self.btn_regen_qr.setMinimumHeight(40)
        self.btn_regen_qr.clicked.connect(self.open_regenerate_qr_dialog)
        top_lay.addWidget(self.btn_regen_qr)

        self.btn_top_calc = QPushButton()
        self.btn_top_calc.setObjectName("GoldBtn")
        self.btn_top_calc.setMinimumHeight(40)
        self.btn_top_calc.clicked.connect(self.open_floating_calculator)
        top_lay.addWidget(self.btn_top_calc)

        self.btn_fullscr = QPushButton()
        self.btn_fullscr.setMinimumHeight(40)
        self.btn_fullscr.clicked.connect(self.toggle_fullscreen)
        top_lay.addWidget(self.btn_fullscr)

        self.lang_btns = {}
        for code, label in [("fr", "FR"), ("en", "EN"), ("ar", "عربي")]:
            b = QPushButton(label)
            b.setCheckable(True)
            b.setMinimumHeight(38)
            b.clicked.connect(lambda _, c=code: self.set_language(c))
            top_lay.addWidget(b)
            self.lang_btns[code] = b

        root_vbox.addWidget(topbar)

        self.alert_bar = QFrame()
        self.alert_bar.setObjectName("AlertBar")
        self.alert_bar.setVisible(False)
        al_lay = QHBoxLayout(self.alert_bar)
        al_lay.setContentsMargins(24, 8, 24, 8)
        self.lbl_alert_prefix = QLabel()
        self.lbl_alert_prefix.setStyleSheet("color: #ffd180; font-weight: 800; font-size: 13px;")
        al_lay.addWidget(self.lbl_alert_prefix)
        self.alert_chips_layout = QHBoxLayout()
        al_lay.addLayout(self.alert_chips_layout)
        al_lay.addStretch()
        root_vbox.addWidget(self.alert_bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_welcome_hub())
        self.stack.addWidget(self._build_counter_pos())
        self.stack.addWidget(self._build_live_board())
        self.stack.addWidget(self._build_stock_page())
        self.stack.addWidget(self._build_menu_page())
        self.stack.addWidget(self._build_sales_page())
        self.stack.addWidget(self._build_calc_page())
        root_vbox.addWidget(self.stack, 1)

    def _build_welcome_hub(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        container = QWidget()
        outer = QVBoxLayout(container)
        outer.setContentsMargins(42, 30, 42, 36)
        outer.setSpacing(24)

        hero = QFrame()
        hero.setObjectName("WelcomeHero")
        h_lay = QVBoxLayout(hero)
        h_lay.setContentsMargins(32, 28, 32, 28)
        h_lay.setSpacing(8)

        self.lbl_wel_kicker = QLabel()
        self.lbl_wel_kicker.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_wel_kicker.setStyleSheet("color: #d4b06a; font-size: 12px; font-weight: 800; letter-spacing: 2px;")

        self.lbl_wel_title = QLabel()
        self.lbl_wel_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_wel_title.setStyleSheet(
            "color: #f4f1ea; font-family: 'DejaVu Serif', Georgia, serif; font-size: 32px; font-weight: bold; letter-spacing: 2px;"
        )

        self.lbl_wel_sub = QLabel()
        self.lbl_wel_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_wel_sub.setWordWrap(True)
        self.lbl_wel_sub.setStyleSheet("color: #b4c0bc; font-size: 14.5px;")

        h_lay.addWidget(self.lbl_wel_kicker)
        h_lay.addWidget(self.lbl_wel_title)
        h_lay.addWidget(self.lbl_wel_sub)
        outer.addWidget(hero)

        stats_row = QHBoxLayout()
        stats_row.setSpacing(16)
        self.hub_stat1_t, self.hub_stat1_v = self._make_kpi_card(stats_row, "#38bdf8")
        self.hub_stat2_t, self.hub_stat2_v = self._make_kpi_card(stats_row, "#2ecc71")
        self.hub_stat3_t, self.hub_stat3_v = self._make_kpi_card(stats_row, "#ebd094")
        self.hub_stat4_t, self.hub_stat4_v = self._make_kpi_card(stats_row, "#ff7b6b")
        outer.addLayout(stats_row)

        choices_grid = QGridLayout()
        choices_grid.setSpacing(20)

        self.card_pos = HubChoiceCard("🧾")
        self.card_pos.clicked.connect(lambda: self.navigate_to(1))

        self.card_live = HubChoiceCard("⚡")
        self.card_live.clicked.connect(lambda: self.navigate_to(2))

        self.card_stock = HubChoiceCard("📦")
        self.card_stock.clicked.connect(lambda: self.navigate_to(3))

        self.card_menu = HubChoiceCard("🍽️")
        self.card_menu.clicked.connect(lambda: self.navigate_to(4))

        self.card_sales = HubChoiceCard("📊")
        self.card_sales.clicked.connect(lambda: self.navigate_to(5))

        self.card_calc = HubChoiceCard("🧮")
        self.card_calc.clicked.connect(lambda: self.navigate_to(6))

        choices_grid.addWidget(self.card_pos, 0, 0)
        choices_grid.addWidget(self.card_live, 0, 1)
        choices_grid.addWidget(self.card_stock, 0, 2)
        choices_grid.addWidget(self.card_menu, 1, 0)
        choices_grid.addWidget(self.card_sales, 1, 1)
        choices_grid.addWidget(self.card_calc, 1, 2)

        outer.addLayout(choices_grid)
        outer.addStretch()

        scroll.setWidget(container)
        return scroll

    def _build_counter_pos(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(20)

        left_panel = QFrame()
        left_panel.setObjectName("PanelCard")
        lp_lay = QVBoxLayout(left_panel)
        lp_lay.setContentsMargins(18, 18, 18, 18)
        lp_lay.setSpacing(14)

        head = QHBoxLayout()
        self.lbl_pos_cat_title = QLabel()
        self.lbl_pos_cat_title.setObjectName("PanelTitle")
        self.input_pos_search = QLineEdit()
        self.input_pos_search.setMinimumHeight(40)
        self.input_pos_search.setMaximumWidth(280)
        self.input_pos_search.textChanged.connect(self._render_pos_menu_grid)
        head.addWidget(self.lbl_pos_cat_title)
        head.addStretch()
        head.addWidget(self.input_pos_search)
        lp_lay.addLayout(head)

        cat_scroll = QScrollArea()
        cat_scroll.setWidgetResizable(True)
        cat_scroll.setFixedHeight(52)
        cat_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        cat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cat_bar_widget = QWidget()
        self.cat_bar_layout = QHBoxLayout(self.cat_bar_widget)
        self.cat_bar_layout.setContentsMargins(0, 0, 0, 0)
        self.cat_bar_layout.setSpacing(8)
        cat_scroll.setWidget(self.cat_bar_widget)
        lp_lay.addWidget(cat_scroll)

        dish_scroll = QScrollArea()
        dish_scroll.setWidgetResizable(True)
        dish_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.dish_grid_widget = QWidget()
        self.dish_grid_layout = QGridLayout(self.dish_grid_widget)
        self.dish_grid_layout.setSpacing(12)
        dish_scroll.setWidget(self.dish_grid_widget)
        lp_lay.addWidget(dish_scroll, 1)

        lay.addWidget(left_panel, 16)

        right_panel = QFrame()
        right_panel.setObjectName("TicketPanel")
        rp_lay = QVBoxLayout(right_panel)
        rp_lay.setContentsMargins(20, 20, 20, 20)
        rp_lay.setSpacing(12)

        rp_head = QHBoxLayout()
        self.lbl_ticket_title = QLabel()
        self.lbl_ticket_title.setObjectName("PanelTitle")
        self.btn_clear_cart = QPushButton()
        self.btn_clear_cart.setObjectName("CrimsonBtn")
        self.btn_clear_cart.clicked.connect(self.clear_cart)
        rp_head.addWidget(self.lbl_ticket_title)
        rp_head.addStretch()
        rp_head.addWidget(self.btn_clear_cart)
        rp_lay.addLayout(rp_head)

        self.combo_channel = QComboBox()
        self.combo_channel.addItem("", "comptoir")
        self.combo_channel.addItem("", "table")
        self.combo_channel.setMinimumHeight(42)
        self.combo_channel.currentIndexChanged.connect(self._on_channel_changed)
        rp_lay.addWidget(self.combo_channel)

        self.combo_table = QComboBox()
        for tnum in range(1, 33):
            self.combo_table.addItem(f"Table N° {tnum:02d}", tnum)
        self.combo_table.setMinimumHeight(42)
        self.combo_table.setVisible(False)
        rp_lay.addWidget(self.combo_table)

        cart_scroll = QScrollArea()
        cart_scroll.setWidgetResizable(True)
        cart_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cart_container = QWidget()
        self.cart_layout = QVBoxLayout(self.cart_container)
        self.cart_layout.setContentsMargins(0, 0, 0, 0)
        self.cart_layout.setSpacing(8)
        self.cart_layout.addStretch()
        cart_scroll.setWidget(self.cart_container)
        rp_lay.addWidget(cart_scroll, 1)

        self.input_kitchen_note = QLineEdit()
        self.input_kitchen_note.setMinimumHeight(40)
        rp_lay.addWidget(self.input_kitchen_note)

        tot_frame = QFrame()
        tot_frame.setObjectName("CalcScreen")
        tot_lay = QHBoxLayout(tot_frame)
        tot_lay.setContentsMargins(14, 12, 14, 12)
        self.lbl_total_due = QLabel()
        self.lbl_total_due.setStyleSheet("font-size: 15px; font-weight: 800; color: #b4c0bc;")
        self.lbl_cart_total = QLabel("0 DA")
        self.lbl_cart_total.setStyleSheet("font-size: 28px; font-weight: 800; color: #ebd094;")
        tot_lay.addWidget(self.lbl_total_due)
        tot_lay.addStretch()
        tot_lay.addWidget(self.lbl_cart_total)
        rp_lay.addWidget(tot_frame)

        act_row = QHBoxLayout()
        act_row.setSpacing(10)
        self.btn_cart_change = QPushButton()
        self.btn_cart_change.setMinimumHeight(52)
        self.btn_cart_change.clicked.connect(self.open_change_for_cart)

        self.btn_checkout = QPushButton()
        self.btn_checkout.setObjectName("GoldBtn")
        self.btn_checkout.setMinimumHeight(52)
        self.btn_checkout.clicked.connect(self.submit_counter_order)

        act_row.addWidget(self.btn_cart_change, 1)
        act_row.addWidget(self.btn_checkout, 2)
        rp_lay.addLayout(act_row)

        lay.addWidget(right_panel, 10)
        return page

    def _build_live_board(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(14)

        head = QHBoxLayout()
        self.lbl_live_board_title = QLabel()
        self.lbl_live_board_title.setObjectName("PanelTitle")
        self.btn_ord_refresh = QPushButton()
        self.btn_ord_refresh.setObjectName("GoldBtn")
        self.btn_ord_refresh.clicked.connect(self.manual_refresh_orders)
        head.addWidget(self.lbl_live_board_title)
        head.addStretch()
        head.addWidget(self.btn_ord_refresh)
        lay.addLayout(head)

        lanes_row = QHBoxLayout()
        lanes_row.setSpacing(16)

        self.lbl_lane_pending, self.lane_pending_layout = self._make_kanban_lane(lanes_row, "#f39c12")
        self.lbl_lane_preparing, self.lane_preparing_layout = self._make_kanban_lane(lanes_row, "#38bdf8")
        self.lbl_lane_ready, self.lane_ready_layout = self._make_kanban_lane(lanes_row, "#2ecc71")

        lay.addLayout(lanes_row, 1)
        return page

    def _make_kanban_lane(self, parent_hbox: QHBoxLayout, accent_color: str):
        frame = QFrame()
        frame.setObjectName("PanelCard")
        v = QVBoxLayout(frame)
        v.setContentsMargins(14, 14, 14, 14)
        v.setSpacing(10)

        lbl = QLabel()
        lbl.setStyleSheet(f"color: {accent_color}; font-size: 13.5px; font-weight: 800; padding-bottom: 4px;")
        v.addWidget(lbl)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        inner = QWidget()
        inner_lay = QVBoxLayout(inner)
        inner_lay.setContentsMargins(0, 0, 0, 0)
        inner_lay.setSpacing(10)
        inner_lay.addStretch()
        scroll.setWidget(inner)
        v.addWidget(scroll, 1)

        parent_hbox.addWidget(frame, 1)
        return lbl, inner_lay

    def _build_stock_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(16)
        self.kpi_stk_total_title, self.kpi_stk_total_val = self._make_kpi_card(kpi_row)
        self.kpi_stk_low_title, self.kpi_stk_low_val = self._make_kpi_card(kpi_row, "#ff7b6b")
        self.kpi_stk_val_title, self.kpi_stk_val_val = self._make_kpi_card(kpi_row)
        lay.addLayout(kpi_row)

        panel = QFrame()
        panel.setObjectName("PanelCard")
        p_lay = QVBoxLayout(panel)
        p_lay.setContentsMargins(18, 18, 18, 18)
        p_lay.setSpacing(12)

        head = QHBoxLayout()
        self.lbl_stock_title = QLabel()
        self.lbl_stock_title.setObjectName("PanelTitle")
        self.input_stock_search = QLineEdit()
        self.input_stock_search.setMinimumHeight(38)
        self.input_stock_search.setMaximumWidth(250)
        self.input_stock_search.textChanged.connect(self._render_stock_table)

        self.chk_low_stock = QCheckBox()
        self.chk_low_stock.stateChanged.connect(self._render_stock_table)

        self.btn_add_stock = QPushButton()
        self.btn_add_stock.setObjectName("GoldBtn")
        self.btn_add_stock.setMinimumHeight(38)
        self.btn_add_stock.clicked.connect(lambda: self.open_stock_dialog(None))

        head.addWidget(self.lbl_stock_title)
        head.addStretch()
        head.addWidget(self.input_stock_search)
        head.addWidget(self.chk_low_stock)
        head.addWidget(self.btn_add_stock)
        p_lay.addLayout(head)

        self.tbl_stock = QTableWidget(0, 7)
        self.tbl_stock.verticalHeader().setVisible(False)
        self.tbl_stock.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_stock.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_stock.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        p_lay.addWidget(self.tbl_stock, 1)

        lay.addWidget(panel, 1)
        return page

    def _build_menu_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)

        panel = QFrame()
        panel.setObjectName("PanelCard")
        p_lay = QVBoxLayout(panel)
        p_lay.setContentsMargins(18, 18, 18, 18)
        p_lay.setSpacing(12)

        head = QHBoxLayout()
        self.lbl_menu_mgmt_title = QLabel()
        self.lbl_menu_mgmt_title.setObjectName("PanelTitle")

        self.input_menu_search = QLineEdit()
        self.input_menu_search.setMinimumHeight(38)
        self.input_menu_search.setMaximumWidth(240)
        self.input_menu_search.textChanged.connect(self._render_menu_mgmt_table)

        self.combo_menu_cat = QComboBox()
        self.combo_menu_cat.setMinimumHeight(38)
        self.combo_menu_cat.setMinimumWidth(190)
        self.combo_menu_cat.currentIndexChanged.connect(self._render_menu_mgmt_table)

        self.btn_add_dish = QPushButton()
        self.btn_add_dish.setObjectName("GoldBtn")
        self.btn_add_dish.setMinimumHeight(38)
        self.btn_add_dish.clicked.connect(lambda: self.open_menu_dialog(None))

        head.addWidget(self.lbl_menu_mgmt_title)
        head.addStretch()
        head.addWidget(self.input_menu_search)
        head.addWidget(self.combo_menu_cat)
        head.addWidget(self.btn_add_dish)
        p_lay.addLayout(head)

        self.tbl_menu = QTableWidget(0, 7)
        self.tbl_menu.verticalHeader().setVisible(False)
        self.tbl_menu.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tbl_menu.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_menu.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_menu.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        p_lay.addWidget(self.tbl_menu, 1)

        lay.addWidget(panel, 1)
        return page

    def _build_sales_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 20, 24, 20)
        lay.setSpacing(16)

        top_row = QHBoxLayout()
        self.lbl_sales_title = QLabel()
        self.lbl_sales_title.setObjectName("PanelTitle")

        self.combo_sales_period = QComboBox()
        self.combo_sales_period.setMinimumHeight(38)
        self.combo_sales_period.addItem("", "today")
        self.combo_sales_period.addItem("", "7d")
        self.combo_sales_period.addItem("", "all")
        self.combo_sales_period.currentIndexChanged.connect(self._render_sales_view)

        self.combo_sales_src = QComboBox()
        self.combo_sales_src.setMinimumHeight(38)
        self.combo_sales_src.addItem("", "all")
        self.combo_sales_src.addItem("", "comptoir")
        self.combo_sales_src.addItem("", "qr_table")
        self.combo_sales_src.currentIndexChanged.connect(self._render_sales_view)

        self.btn_export_csv = QPushButton()
        self.btn_export_csv.setObjectName("GoldBtn")
        self.btn_export_csv.setMinimumHeight(38)
        self.btn_export_csv.clicked.connect(self.export_sales_csv)

        top_row.addWidget(self.lbl_sales_title)
        top_row.addStretch()
        top_row.addWidget(self.combo_sales_period)
        top_row.addWidget(self.combo_sales_src)
        top_row.addWidget(self.btn_export_csv)
        lay.addLayout(top_row)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(16)
        self.kpi_rev_t, self.kpi_rev_v = self._make_kpi_card(kpi_row)
        self.kpi_ord_t, self.kpi_ord_v = self._make_kpi_card(kpi_row)
        self.kpi_avg_t, self.kpi_avg_v = self._make_kpi_card(kpi_row)
        self.kpi_spl_t, self.kpi_spl_v = self._make_kpi_card(kpi_row)
        lay.addLayout(kpi_row)

        split_row = QHBoxLayout()
        split_row.setSpacing(16)

        top_panel = QFrame()
        top_panel.setObjectName("PanelCard")
        tp_lay = QVBoxLayout(top_panel)
        tp_lay.setContentsMargins(16, 16, 16, 16)
        self.lbl_top_dishes = QLabel()
        self.lbl_top_dishes.setObjectName("PanelTitle")
        tp_lay.addWidget(self.lbl_top_dishes)
        self.top_dishes_box = QVBoxLayout()
        self.top_dishes_box.setSpacing(8)
        tp_lay.addLayout(self.top_dishes_box)
        tp_lay.addStretch()
        split_row.addWidget(top_panel, 1)

        jrnl_panel = QFrame()
        jrnl_panel.setObjectName("PanelCard")
        jp_lay = QVBoxLayout(jrnl_panel)
        jp_lay.setContentsMargins(16, 16, 16, 16)
        self.lbl_sales_journal = QLabel()
        self.lbl_sales_journal.setObjectName("PanelTitle")
        jp_lay.addWidget(self.lbl_sales_journal)
        self.tbl_sales = QTableWidget(0, 6)
        self.tbl_sales.verticalHeader().setVisible(False)
        self.tbl_sales.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tbl_sales.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.tbl_sales.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        jp_lay.addWidget(self.tbl_sales, 1)
        split_row.addWidget(jrnl_panel, 2)

        lay.addLayout(split_row, 1)
        return page

    def _build_calc_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        shell = QFrame()
        shell.setObjectName("TicketPanel")
        shell.setFixedWidth(480)
        sh_lay = QVBoxLayout(shell)
        self.main_calc_widget = TactileCalculatorWidget(self.tr_text, 0.0)
        sh_lay.addWidget(self.main_calc_widget)
        lay.addWidget(shell)
        return page

    def _make_kpi_card(self, parent_layout: QHBoxLayout, color: str = "#ebd094"):
        card = QFrame()
        card.setObjectName("PanelCard")
        v = QVBoxLayout(card)
        v.setContentsMargins(18, 14, 18, 14)
        v.setSpacing(4)
        lbl_t = QLabel()
        lbl_t.setStyleSheet("color: #b4c0bc; font-size: 12.5px; font-weight: 700;")
        lbl_v = QLabel("0")
        lbl_v.setStyleSheet(f"color: {color}; font-size: 24px; font-weight: 800;")
        v.addWidget(lbl_t)
        v.addWidget(lbl_v)
        parent_layout.addWidget(card)
        return lbl_t, lbl_v

    def navigate_to(self, page_idx: int):
        self.stack.setCurrentIndex(page_idx)
        self.btn_home.setVisible(page_idx != 0)
        if page_idx == 5:
            self._render_sales_view()

    def toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _update_clock(self):
        self.lbl_clock.setText(datetime.now().strftime("%H:%M:%S"))

    def set_language(self, lang: str):
        self.lang = lang
        for code, b in self.lang_btns.items():
            b.setChecked(code == lang)

        direction = Qt.LayoutDirection.RightToLeft if lang == "ar" else Qt.LayoutDirection.LeftToRight
        self.setLayoutDirection(direction)

        self.setWindowTitle(self.tr_text("app_title"))
        self.btn_home.setText(self.tr_text("btn_home"))
        self.btn_home.setVisible(self.stack.currentIndex() != 0)
        self.btn_intro.setText(self.tr_text("btn_intro"))
        self.btn_regen_qr.setText(self.tr_text("btn_regen_qr"))
        self.lbl_tagline.setText(self.tr_text("brand_tagline"))
        self.lbl_mode_badge.setText(
            self.tr_text("mode_cloud") if self.store.cloud_url else self.tr_text("mode_local")
        )
        self.btn_top_calc.setText(self.tr_text("btn_calc_f2"))
        self.btn_fullscr.setText(self.tr_text("btn_fullscreen"))
        self.lbl_alert_prefix.setText(self.tr_text("waiter_alert_prefix"))

        self.lbl_wel_kicker.setText(self.tr_text("welcome_kicker"))
        self.lbl_wel_title.setText(self.tr_text("welcome_heading"))
        self.lbl_wel_sub.setText(self.tr_text("welcome_sub"))
        self.hub_stat1_t.setText(self.tr_text("stat_active_orders"))
        self.hub_stat2_t.setText(self.tr_text("stat_today_rev"))
        self.hub_stat3_t.setText(self.tr_text("stat_menu_items"))
        self.hub_stat4_t.setText(self.tr_text("stat_low_stock"))

        self.lbl_pos_cat_title.setText(self.tr_text("pos_catalog_title"))
        self.input_pos_search.setPlaceholderText(self.tr_text("search_dish"))
        self.lbl_ticket_title.setText(self.tr_text("ticket_title"))
        self.btn_clear_cart.setText(self.tr_text("btn_clear"))
        self.combo_channel.setItemText(0, self.tr_text("channel_counter"))
        self.combo_channel.setItemText(1, self.tr_text("channel_table"))
        self.input_kitchen_note.setPlaceholderText(self.tr_text("kitchen_note"))
        self.lbl_total_due.setText(self.tr_text("total_due"))
        self.btn_cart_change.setText(self.tr_text("btn_change"))
        self.btn_checkout.setText(self.tr_text("btn_checkout"))

        self.lbl_live_board_title.setText(self.tr_text("live_board_title"))
        self.lbl_lane_pending.setText(self.tr_text("lane_pending"))
        self.lbl_lane_preparing.setText(self.tr_text("lane_preparing"))
        self.lbl_lane_ready.setText(self.tr_text("lane_ready"))
        self.btn_ord_refresh.setText(self.tr_text("btn_refresh"))

        self.kpi_stk_total_title.setText(self.tr_text("kpi_stock_total"))
        self.kpi_stk_low_title.setText(self.tr_text("kpi_stock_low"))
        self.kpi_stk_val_title.setText(self.tr_text("kpi_stock_val"))
        self.lbl_stock_title.setText(self.tr_text("stock_title"))
        self.input_stock_search.setPlaceholderText(self.tr_text("search_stock"))
        self.chk_low_stock.setText(self.tr_text("low_only"))
        self.btn_add_stock.setText(self.tr_text("btn_add_stock"))
        self.tbl_stock.setHorizontalHeaderLabels([
            self.tr_text("col_item"), self.tr_text("col_cat"), self.tr_text("col_qty"),
            self.tr_text("col_min"), self.tr_text("col_cost"), self.tr_text("col_adjust"),
            self.tr_text("col_actions"),
        ])

        self.lbl_menu_mgmt_title.setText(self.tr_text("menu_title"))
        self.input_menu_search.setPlaceholderText(self.tr_text("search_dish"))
        self.btn_add_dish.setText(self.tr_text("btn_add_dish"))
        self.tbl_menu.setHorizontalHeaderLabels([
            "ID", self.tr_text("col_cat"), self.tr_text("col_dish"), self.tr_text("col_desc"),
            self.tr_text("col_price"), self.tr_text("col_status"), self.tr_text("col_actions"),
        ])

        self.lbl_sales_title.setText(self.tr_text("sales_title"))
        self.combo_sales_period.setItemText(0, self.tr_text("period_today"))
        self.combo_sales_period.setItemText(1, self.tr_text("period_7d"))
        self.combo_sales_period.setItemText(2, self.tr_text("period_all"))
        self.combo_sales_src.setItemText(0, self.tr_text("src_all"))
        self.combo_sales_src.setItemText(1, self.tr_text("src_counter"))
        self.combo_sales_src.setItemText(2, self.tr_text("src_qr"))
        self.btn_export_csv.setText(self.tr_text("btn_export_csv"))
        self.kpi_rev_t.setText(self.tr_text("kpi_rev"))
        self.kpi_ord_t.setText(self.tr_text("kpi_orders"))
        self.kpi_avg_t.setText(self.tr_text("kpi_avg"))
        self.kpi_spl_t.setText(self.tr_text("kpi_split"))
        self.lbl_top_dishes.setText(self.tr_text("top_dishes"))
        self.lbl_sales_journal.setText(self.tr_text("sales_journal"))
        self.tbl_sales.setHorizontalHeaderLabels([
            "#", self.tr_text("col_time"), self.tr_text("col_channel"),
            self.tr_text("col_items"), self.tr_text("col_status"), self.tr_text("col_total"),
        ])

        self.main_calc_widget.retranslate()
        self._update_hub_cards()
        self._render_category_pills()
        self._render_pos_menu_grid()
        self._render_cart()
        self._render_live_lanes()
        self._render_stock_table()
        self._render_menu_mgmt_table()
        self._render_sales_view()

    def reload_menu(self):
        self.menu_items = self.store.get_menu()
        self._render_category_pills()
        self._render_pos_menu_grid()
        self._populate_menu_cat_combo()
        self._render_menu_mgmt_table()
        self._update_hub_cards()

    def reload_stock(self):
        self.stock_items = self.store.get_stock()
        low_count = sum(1 for s in self.stock_items if s["quantity"] <= s["min_threshold"])
        total_val = sum(s["quantity"] * (s.get("unit_cost") or 0) for s in self.stock_items)
        self.kpi_stk_total_val.setText(str(len(self.stock_items)))
        self.kpi_stk_low_val.setText(str(low_count))
        self.kpi_stk_val_val.setText(self.fmt_da(total_val))
        self._render_stock_table()
        self._update_hub_cards()

    def manual_refresh_orders(self):
        self.on_live_data_synced(self.store.get_orders(), self.store.get_alerts(), initial=False)

    def on_live_data_synced(self, orders: list[dict], alerts: list[dict], initial: bool = False):
        ring = False
        if orders:
            max_id = max(o["id"] for o in orders)
            if not initial and self.last_known_order_id > 0 and max_id > self.last_known_order_id:
                ring = True
                for o in orders:
                    if o["id"] > self.last_known_order_id:
                        self._fresh_until[o["id"]] = time.monotonic() + 8.0
            self.last_known_order_id = max(max_id, self.last_known_order_id)
        if alerts:
            max_alert = max(a["id"] for a in alerts)
            if not initial and max_alert > self.last_known_alert_id:
                ring = True
            self.last_known_alert_id = max(max_alert, self.last_known_alert_id)
        if ring:
            self.chime.play()

        self.orders_list = orders
        self.alerts_list = alerts
        self._render_live_lanes()
        self._render_alerts_bar()
        self._update_hub_cards()
        if self.stack.currentIndex() == 5:
            self._render_sales_view()

    def _update_hub_cards(self):
        active_ord = sum(1 for o in self.orders_list if o["status"] in ("pending", "preparing", "ready"))
        low_stk = sum(1 for s in self.stock_items if s["quantity"] <= s["min_threshold"])
        today_str = datetime.now().strftime("%Y-%m-%d")
        today_rev = sum(
            float(o["total_price"] or 0)
            for o in self.orders_list
            if o["status"] != "cancelled" and str(o.get("created_at") or "").startswith(today_str)
        )

        self.hub_stat1_v.setText(str(active_ord))
        self.hub_stat2_v.setText(self.fmt_da(today_rev))
        self.hub_stat3_v.setText(str(len(self.menu_items)))
        self.hub_stat4_v.setText(str(low_stk))

        self.card_pos.set_content(
            self.tr_text("card_pos_title"),
            self.tr_text("card_pos_desc"),
            self.tr_text("card_pos_badge"),
        )
        self.card_live.set_content(
            self.tr_text("card_live_title"),
            self.tr_text("card_live_desc"),
            f"{active_ord} {self.tr_text('card_live_badge')}",
            warn=active_ord > 0,
        )
        self.card_stock.set_content(
            self.tr_text("card_stock_title"),
            self.tr_text("card_stock_desc"),
            f"{low_stk} {self.tr_text('card_stock_badge')}",
            warn=low_stk > 0,
        )
        self.card_menu.set_content(
            self.tr_text("card_menu_title"),
            self.tr_text("card_menu_desc"),
            f"{len(self.menu_items)} {self.tr_text('card_menu_badge')}",
        )
        self.card_sales.set_content(
            self.tr_text("card_sales_title"),
            self.tr_text("card_sales_desc"),
            self.tr_text("card_sales_badge"),
        )
        self.card_calc.set_content(
            self.tr_text("card_calc_title"),
            self.tr_text("card_calc_desc"),
            self.tr_text("card_calc_badge"),
        )

    def _render_alerts_bar(self):
        while self.alert_chips_layout.count():
            item = self.alert_chips_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not self.alerts_list:
            self.alert_bar.setVisible(False)
            return

        self.alert_bar.setVisible(True)
        for al in self.alerts_list:
            chip = QPushButton(f"Table N°{al['table_number']} ({al['created_at'][11:16]}) — {self.tr_text('resolve_btn')}")
            chip.setObjectName("EmeraldBtn")
            chip.clicked.connect(lambda _, aid=al["id"]: self._resolve_alert(aid))
            self.alert_chips_layout.addWidget(chip)

    def _resolve_alert(self, alert_id: int):
        self.store.resolve_alert(alert_id)
        self.manual_refresh_orders()

    def _render_category_pills(self):
        while self.cat_bar_layout.count():
            item = self.cat_bar_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        cats = ["ALL"] + sorted({m["category"] for m in self.menu_items})
        for cat in cats:
            btn = QPushButton(self.tr_text("all_categories") if cat == "ALL" else cat)
            btn.setCheckable(True)
            btn.setChecked(self.selected_cat == cat)
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _, c=cat: self._select_pos_category(c))
            self.cat_bar_layout.addWidget(btn)
        self.cat_bar_layout.addStretch()

    def _select_pos_category(self, cat: str):
        self.selected_cat = cat
        self._render_category_pills()
        self._render_pos_menu_grid()

    def _render_pos_menu_grid(self):
        while self.dish_grid_layout.count():
            item = self.dish_grid_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        query = self.input_pos_search.text().strip().lower()
        filtered = [
            m for m in self.menu_items
            if (self.selected_cat == "ALL" or m["category"] == self.selected_cat)
            and (not query or query in m["name"].lower() or query in m["category"].lower())
        ]

        cols = 3
        for idx, dish in enumerate(filtered):
            avail = bool(dish["available"])
            card = QPushButton()
            card.setObjectName("DishTile" if avail else "DishTileDisabled")
            card.setEnabled(avail)
            card.setMinimumHeight(104)
            status_txt = "" if avail else f"\n[{self.tr_text('avail_no')}]"
            card.setText(f"{dish['name']}\n\n{dish['price']}{status_txt}")
            card.clicked.connect(lambda _, d=dish: self.add_to_cart(d))
            self.dish_grid_layout.addWidget(card, idx // cols, idx % cols)

    def _on_channel_changed(self):
        self.combo_table.setVisible(self.combo_channel.currentData() == "table")

    def add_to_cart(self, dish: dict):
        if not dish["available"]:
            return
        for line in self.cart:
            if line["id"] == dish["id"]:
                line["qty"] += 1
                self._render_cart()
                return
        self.cart.append({
            "id": dish["id"],
            "name": dish["name"],
            "price": self.parse_price(dish["price"]),
            "qty": 1,
        })
        self._render_cart()

    def update_cart_qty(self, dish_id: int, delta: int):
        for i, line in enumerate(self.cart):
            if line["id"] == dish_id:
                line["qty"] += delta
                if line["qty"] <= 0:
                    self.cart.pop(i)
                break
        self._render_cart()

    def clear_cart(self):
        self.cart.clear()
        self.input_kitchen_note.clear()
        self._render_cart()

    def cart_total(self) -> float:
        return sum(c["price"] * c["qty"] for c in self.cart)

    def _render_cart(self):
        while self.cart_layout.count():
            item = self.cart_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        tot = self.cart_total()
        self.lbl_cart_total.setText(self.fmt_da(tot))
        self.main_calc_widget.set_order_total(tot, open_change_tab=False)

        if not self.cart:
            empty_lbl = QLabel(self.tr_text("empty_ticket"))
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty_lbl.setStyleSheet("color: #7c8c87; padding: 48px 16px; font-size: 13.5px;")
            self.cart_layout.addWidget(empty_lbl)
            self.cart_layout.addStretch()
            return

        for line in self.cart:
            row_frame = QFrame()
            row_frame.setObjectName("CartRow")
            r_lay = QHBoxLayout(row_frame)
            r_lay.setContentsMargins(12, 8, 12, 8)

            info = QLabel(
                f"<b style='font-size:13.5px;'>{line['name']}</b><br>"
                f"<span style='color:#d4b06a;'>{self.fmt_da(line['price'])} × {line['qty']} = <b>{self.fmt_da(line['price'] * line['qty'])}</b></span>"
            )
            info.setWordWrap(True)

            btn_minus = QPushButton("−")
            btn_minus.setFixedSize(34, 34)
            btn_minus.clicked.connect(lambda _, did=line["id"]: self.update_cart_qty(did, -1))

            lbl_q = QLabel(str(line["qty"]))
            lbl_q.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_q.setFixedWidth(28)
            lbl_q.setStyleSheet("font-weight: 800; font-size: 15px;")

            btn_plus = QPushButton("+")
            btn_plus.setFixedSize(34, 34)
            btn_plus.clicked.connect(lambda _, did=line["id"]: self.update_cart_qty(did, 1))

            r_lay.addWidget(info, 1)
            r_lay.addWidget(btn_minus)
            r_lay.addWidget(lbl_q)
            r_lay.addWidget(btn_plus)
            self.cart_layout.addWidget(row_frame)

        self.cart_layout.addStretch()

    def submit_counter_order(self):
        if not self.cart:
            return
        is_table = self.combo_channel.currentData() == "table"
        table_num = int(self.combo_table.currentData()) if is_table else 0
        order_type = "qr_table" if is_table else "comptoir"
        items_str = ", ".join(f"{c['qty']}x {c['name']}" for c in self.cart)
        notes = self.input_kitchen_note.text().strip()
        tot = self.cart_total()

        try:
            created = self.store.create_order(table_num, items_str, tot, notes, order_type)
        except Exception as e:
            QMessageBox.critical(self, "PARADISE", self.tr_text("order_refused").replace("{err}", str(e)))
            return
        receipt_data = {
            "id": created.get("order_id", "?"),
            "table_number": table_num,
            "items_lines": list(self.cart),
            "items_str": items_str,
            "total_price": tot,
            "notes": notes,
            "created_at": created.get("created_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        }
        self.clear_cart()
        self.manual_refresh_orders()
        self.show_receipt_dialog(receipt_data)

    def _render_live_lanes(self):
        lanes = {
            "pending": self.lane_pending_layout,
            "preparing": self.lane_preparing_layout,
            "ready": self.lane_ready_layout,
        }
        for lay in lanes.values():
            while lay.count():
                item = lay.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()

        for o in self.orders_list:
            st = o["status"]
            if st not in lanes:
                continue

            card = QFrame()
            card.setObjectName(f"OrderCard_{st}")
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(12, 12, 12, 12)
            c_lay.setSpacing(8)

            is_cnt = o["table_number"] == 0 or o.get("order_type") == "comptoir"
            src_txt = "🧾 COMPTOIR" if is_cnt else f"📱 TABLE {o['table_number']:02d}"

            top = QHBoxLayout()
            top.addWidget(QLabel(f"<b style='color:#d4b06a; font-size:15px;'>#{o['id']}</b>  <b style='font-size:14px;'>{src_txt}</b>"))
            top.addStretch()
            top.addWidget(QLabel(f"🕒 {str(o['created_at'])[11:16]}"))
            c_lay.addLayout(top)

            lbl_items = QLabel(self._items_rich_html(o["items"]))
            lbl_items.setTextFormat(Qt.TextFormat.RichText)
            lbl_items.setWordWrap(True)
            lbl_items.setStyleSheet("color: #f4f1ea; font-size: 13.5px;")
            c_lay.addWidget(lbl_items)

            if o.get("notes"):
                lbl_n = QLabel(f"📝 {o['notes']}")
                lbl_n.setWordWrap(True)
                lbl_n.setStyleSheet("color: #f39c12; font-size: 12.5px; font-weight: 700;")
                c_lay.addWidget(lbl_n)

            tot_lbl = QLabel(self.fmt_da(o["total_price"]))
            tot_lbl.setStyleSheet("color: #ebd094; font-weight: 800; font-size: 16px;")
            c_lay.addWidget(tot_lbl)

            btns = QHBoxLayout()
            btns.setSpacing(6)
            oid = o["id"]
            if st == "pending":
                b_prep = QPushButton(self.tr_text("act_prepare"))
                b_prep.setObjectName("GoldBtn")
                b_prep.setMinimumHeight(38)
                b_prep.clicked.connect(lambda _, i=oid: self._change_order_status(i, "preparing"))
                btns.addWidget(b_prep)
            elif st == "preparing":
                b_rdy = QPushButton(self.tr_text("act_ready"))
                b_rdy.setObjectName("EmeraldBtn")
                b_rdy.setMinimumHeight(38)
                b_rdy.clicked.connect(lambda _, i=oid: self._change_order_status(i, "ready"))
                btns.addWidget(b_rdy)
            elif st == "ready":
                b_pay = QPushButton(self.tr_text("act_pay"))
                b_pay.setObjectName("GoldBtn")
                b_pay.setMinimumHeight(38)
                b_pay.clicked.connect(lambda _, i=oid: self._change_order_status(i, "paid"))
                btns.addWidget(b_pay)

            b_prt = QPushButton("🖨️")
            b_prt.setMinimumHeight(38)
            b_prt.setFixedWidth(42)
            b_prt.clicked.connect(lambda _, ord_obj=o: self.show_receipt_dialog({
                "id": ord_obj["id"],
                "table_number": ord_obj["table_number"],
                "items_lines": None,
                "items_str": ord_obj["items"],
                "total_price": ord_obj["total_price"],
                "notes": ord_obj.get("notes", ""),
                "created_at": ord_obj["created_at"],
            }))
            btns.addWidget(b_prt)

            b_can = QPushButton("✕")
            b_can.setObjectName("CrimsonBtn")
            b_can.setMinimumHeight(38)
            b_can.setFixedWidth(38)
            b_can.clicked.connect(lambda _, i=oid: self._change_order_status(i, "cancelled"))
            btns.addWidget(b_can)

            c_lay.addLayout(btns)
            if self._fresh_until.get(oid, 0) > time.monotonic():
                card.setProperty("fresh", True)
            lanes[st].addWidget(card)
            if self._lanes_rendered_once and oid not in self._seen_card_ids:
                self._animate_card_entrance(card)
            self._seen_card_ids.add(oid)

        for lay in lanes.values():
            lay.addStretch()
        self._lanes_rendered_once = True

    def _items_rich_html(self, items: str) -> str:
        rows = []
        for it in split_order_items(items):
            rows.append(
                f"<div style='margin:1px 0;'><b style='color:#ebd094;'>{it['qty']}×</b> {html.escape(it['name'])}</div>"
            )
            for opt in it["options"]:
                color = "#f5b971" if opt.lower().startswith("note") else "#d4b06a"
                rows.append(
                    f"<div style='margin:0 0 1px 18px; color:{color}; font-size:12px;'>↳ {html.escape(opt)}</div>"
                )
        return "".join(rows) or html.escape(str(items or ""))

    def _animate_card_entrance(self, card: QFrame):
        """Fade + unfold a newly arrived order card (GPU-light: opacity + height)."""
        effect = QGraphicsOpacityEffect(card)
        effect.setOpacity(0.0)
        card.setGraphicsEffect(effect)
        target_h = max(card.sizeHint().height(), 120) + 40
        fade = QPropertyAnimation(effect, b"opacity", card)
        fade.setDuration(520)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        fade.setEasingCurve(QEasingCurve.Type.OutCubic)
        grow = QPropertyAnimation(card, b"maximumHeight", card)
        grow.setDuration(460)
        grow.setStartValue(0)
        grow.setEndValue(target_h)
        grow.setEasingCurve(QEasingCurve.Type.OutBack)
        group = QParallelAnimationGroup(card)
        group.addAnimation(fade)
        group.addAnimation(grow)

        def _done():
            card.setMaximumHeight(16777215)
            card.setGraphicsEffect(None)

        group.finished.connect(_done)
        group.start()

    def _change_order_status(self, order_id: int, status: str):
        self.store.update_order_status(order_id, status)
        self.manual_refresh_orders()

    def _render_stock_table(self):
        q = self.input_stock_search.text().strip().lower()
        low_only = self.chk_low_stock.isChecked()
        filtered = [
            s for s in self.stock_items
            if (not low_only or s["quantity"] <= s["min_threshold"])
            and (not q or q in s["name"].lower() or q in s["category"].lower())
        ]

        self.tbl_stock.setRowCount(len(filtered))
        for r, s in enumerate(filtered):
            is_low = s["quantity"] <= s["min_threshold"]
            self.tbl_stock.setRowHeight(r, 50)

            name_item = QTableWidgetItem(f"{'⚠️ ' if is_low else ''}{s['name']}")
            qty_item = QTableWidgetItem(f"{s['quantity']} {s['unit']}")
            if is_low:
                name_item.setForeground(QColor("#ff7b6b"))
                qty_item.setForeground(QColor("#ff7b6b"))
            else:
                qty_item.setForeground(QColor("#2ecc71"))

            self.tbl_stock.setItem(r, 0, name_item)
            self.tbl_stock.setItem(r, 1, QTableWidgetItem(s["category"]))
            self.tbl_stock.setItem(r, 2, qty_item)
            self.tbl_stock.setItem(r, 3, QTableWidgetItem(f"{s['min_threshold']} {s['unit']}"))
            self.tbl_stock.setItem(r, 4, QTableWidgetItem(self.fmt_da(s.get("unit_cost") or 0)))

            adj_w = QWidget()
            adj_l = QHBoxLayout(adj_w)
            adj_l.setContentsMargins(4, 4, 4, 4)
            adj_l.setSpacing(5)
            for delta in (-1, 1, 5, 10):
                b = QPushButton(f"{delta:+d}")
                b.setObjectName("CrimsonBtn" if delta < 0 else "EmeraldBtn")
                b.clicked.connect(lambda _, sid=s["id"], d=delta: self._adjust_stock_and_reload(sid, d))
                adj_l.addWidget(b)
            self.tbl_stock.setCellWidget(r, 5, adj_w)

            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 4, 4, 4)
            act_l.setSpacing(6)
            b_ed = QPushButton("✏️")
            b_ed.clicked.connect(lambda _, item=s: self.open_stock_dialog(item))
            b_dl = QPushButton("🗑️")
            b_dl.setObjectName("CrimsonBtn")
            b_dl.clicked.connect(lambda _, sid=s["id"]: self._delete_stock(sid))
            act_l.addWidget(b_ed)
            act_l.addWidget(b_dl)
            self.tbl_stock.setCellWidget(r, 6, act_w)

    def _adjust_stock_and_reload(self, stock_id: int, delta: float):
        self.store.adjust_stock(stock_id, delta)
        self.reload_stock()

    def _delete_stock(self, stock_id: int):
        if QMessageBox.question(self, "Stock", self.tr_text("confirm_delete")) == QMessageBox.StandardButton.Yes:
            self.store.delete_stock_item(stock_id)
            self.reload_stock()

    def open_stock_dialog(self, item: dict | None):
        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr_text("btn_add_stock"))
        dlg.setMinimumWidth(420)
        form = QFormLayout(dlg)
        form.setSpacing(12)

        ed_name = QLineEdit(item["name"] if item else "")
        ed_cat = QLineEdit(item["category"] if item else "Ingrédients")
        sp_qty = QDoubleSpinBox()
        sp_qty.setRange(0, 100000)
        sp_qty.setValue(float(item["quantity"]) if item else 10.0)
        ed_unit = QLineEdit(item["unit"] if item else "kg")
        sp_min = QDoubleSpinBox()
        sp_min.setRange(0, 100000)
        sp_min.setValue(float(item["min_threshold"]) if item else 3.0)
        sp_cost = QDoubleSpinBox()
        sp_cost.setRange(0, 1000000)
        sp_cost.setDecimals(0)
        sp_cost.setSuffix(" DA")
        sp_cost.setValue(float(item.get("unit_cost") or 0) if item else 0.0)

        form.addRow(self.tr_text("col_item"), ed_name)
        form.addRow(self.tr_text("col_cat"), ed_cat)
        form.addRow(self.tr_text("col_qty"), sp_qty)
        form.addRow("Unité", ed_unit)
        form.addRow(self.tr_text("col_min"), sp_min)
        form.addRow(self.tr_text("col_cost"), sp_cost)

        btns = QHBoxLayout()
        b_save = QPushButton(self.tr_text("btn_save"))
        b_save.setObjectName("GoldBtn")
        b_cancel = QPushButton(self.tr_text("btn_cancel"))
        b_cancel.clicked.connect(dlg.reject)
        b_save.clicked.connect(dlg.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_save)
        form.addRow(btns)

        if dlg.exec() == QDialog.DialogCode.Accepted and ed_name.text().strip():
            self.store.save_stock_item(
                item["id"] if item else None,
                ed_name.text().strip(),
                ed_cat.text().strip() or "Ingrédients",
                sp_qty.value(),
                ed_unit.text().strip() or "unités",
                sp_min.value(),
                sp_cost.value(),
            )
            self.reload_stock()

    def _populate_menu_cat_combo(self):
        cur = self.combo_menu_cat.currentData()
        self.combo_menu_cat.blockSignals(True)
        self.combo_menu_cat.clear()
        self.combo_menu_cat.addItem(self.tr_text("all_categories"), "ALL")
        for c in sorted({m["category"] for m in self.menu_items}):
            self.combo_menu_cat.addItem(c, c)
        idx = self.combo_menu_cat.findData(cur)
        self.combo_menu_cat.setCurrentIndex(idx if idx >= 0 else 0)
        self.combo_menu_cat.blockSignals(False)

    def _render_menu_mgmt_table(self):
        q = self.input_menu_search.text().strip().lower()
        cat_f = self.combo_menu_cat.currentData() or "ALL"
        filtered = [
            m for m in self.menu_items
            if (cat_f == "ALL" or m["category"] == cat_f)
            and (not q or q in m["name"].lower() or q in (m.get("description") or "").lower())
        ]

        self.tbl_menu.setRowCount(len(filtered))
        for r, m in enumerate(filtered):
            self.tbl_menu.setRowHeight(r, 50)
            self.tbl_menu.setItem(r, 0, QTableWidgetItem(f"#{m['id']}"))
            self.tbl_menu.setItem(r, 1, QTableWidgetItem(m["category"]))
            self.tbl_menu.setItem(r, 2, QTableWidgetItem(m["name"]))
            self.tbl_menu.setItem(r, 3, QTableWidgetItem(m.get("description") or "—"))

            btn_price = QPushButton(f"💰 {m['price']}")
            btn_price.setObjectName("GoldBtn")
            btn_price.clicked.connect(lambda _, dish=m: self._quick_edit_price(dish))
            self.tbl_menu.setCellWidget(r, 4, btn_price)

            avail = bool(m["available"])
            btn_av = QPushButton(f"● {self.tr_text('avail_yes' if avail else 'avail_no')}")
            btn_av.setObjectName("EmeraldBtn" if avail else "CrimsonBtn")
            btn_av.clicked.connect(lambda _, did=m["id"]: self._toggle_dish_avail(did))
            self.tbl_menu.setCellWidget(r, 5, btn_av)

            act_w = QWidget()
            act_l = QHBoxLayout(act_w)
            act_l.setContentsMargins(4, 4, 4, 4)
            act_l.setSpacing(6)
            b_ed = QPushButton("✏️")
            b_ed.clicked.connect(lambda _, dish=m: self.open_menu_dialog(dish))
            b_dl = QPushButton("🗑️")
            b_dl.setObjectName("CrimsonBtn")
            b_dl.clicked.connect(lambda _, did=m["id"]: self._delete_dish(did))
            act_l.addWidget(b_ed)
            act_l.addWidget(b_dl)
            self.tbl_menu.setCellWidget(r, 6, act_w)

    def _quick_edit_price(self, dish: dict):
        new_price, ok = QInputDialog.getText(
            self,
            self.tr_text("col_price"),
            f"{dish['name']} :",
            text=str(dish["price"]),
        )
        if ok and new_price.strip():
            self.store.update_menu_item(
                dish["id"],
                dish["category"],
                dish["name"],
                dish.get("description") or "",
                new_price.strip(),
                dish["available"],
            )
            self.reload_menu()

    def _toggle_dish_avail(self, dish_id: int):
        self.store.toggle_menu_available(dish_id)
        self.reload_menu()

    def _delete_dish(self, dish_id: int):
        if QMessageBox.question(self, "Menu", self.tr_text("confirm_delete")) == QMessageBox.StandardButton.Yes:
            self.store.delete_menu_item(dish_id)
            self.reload_menu()

    def open_menu_dialog(self, dish: dict | None):
        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr_text("btn_add_dish"))
        dlg.setMinimumWidth(420)
        form = QFormLayout(dlg)
        form.setSpacing(12)

        combo_cat = QComboBox()
        combo_cat.setEditable(True)
        for c in sorted({m["category"] for m in self.menu_items}):
            combo_cat.addItem(c)
        if dish:
            combo_cat.setCurrentText(dish["category"])

        ed_name = QLineEdit(dish["name"] if dish else "")
        ed_desc = QLineEdit(dish.get("description", "") if dish else "")
        ed_price = QLineEdit(str(dish["price"]) if dish else "600 DA")
        chk_av = QCheckBox(self.tr_text("avail_yes"))
        chk_av.setChecked(bool(dish["available"]) if dish else True)

        form.addRow(self.tr_text("col_cat"), combo_cat)
        form.addRow(self.tr_text("col_dish"), ed_name)
        form.addRow(self.tr_text("col_desc"), ed_desc)
        form.addRow(self.tr_text("col_price"), ed_price)
        form.addRow(self.tr_text("col_status"), chk_av)

        btns = QHBoxLayout()
        b_save = QPushButton(self.tr_text("btn_save"))
        b_save.setObjectName("GoldBtn")
        b_cancel = QPushButton(self.tr_text("btn_cancel"))
        b_cancel.clicked.connect(dlg.reject)
        b_save.clicked.connect(dlg.accept)
        btns.addWidget(b_cancel)
        btns.addWidget(b_save)
        form.addRow(btns)

        if dlg.exec() == QDialog.DialogCode.Accepted and ed_name.text().strip():
            cat_val = combo_cat.currentText().strip() or "Spécialités"
            name_val = ed_name.text().strip()
            desc_val = ed_desc.text().strip()
            price_val = ed_price.text().strip() or "0 DA"
            av_val = 1 if chk_av.isChecked() else 0

            if dish:
                self.store.update_menu_item(dish["id"], cat_val, name_val, desc_val, price_val, av_val)
            else:
                self.store.add_menu_item(cat_val, name_val, desc_val, price_val, av_val)
            self.reload_menu()

    def _filtered_sales(self) -> list[dict]:
        period = self.combo_sales_period.currentData() or "today"
        src = self.combo_sales_src.currentData() or "all"
        now = datetime.now()
        today_str = now.strftime("%Y-%m-%d")
        week_ago = now - timedelta(days=7)

        res = []
        for o in self.orders_list:
            if o["status"] == "cancelled":
                continue
            is_cnt = o["table_number"] == 0 or o.get("order_type") == "comptoir"
            if src == "comptoir" and not is_cnt:
                continue
            if src == "qr_table" and is_cnt:
                continue

            created = str(o.get("created_at") or "")
            if period == "today" and not created.startswith(today_str):
                continue
            if period == "7d":
                try:
                    dt = datetime.strptime(created[:19], "%Y-%m-%d %H:%M:%S")
                    if dt < week_ago:
                        continue
                except Exception:
                    pass
            res.append(o)
        return res

    def _render_sales_view(self):
        rows = self._filtered_sales()
        total_rev = sum(float(o["total_price"] or 0) for o in rows)
        count = len(rows)
        avg = total_rev / count if count else 0.0
        cnt_rev = sum(float(o["total_price"] or 0) for o in rows if o["table_number"] == 0 or o.get("order_type") == "comptoir")
        qr_rev = total_rev - cnt_rev

        self.kpi_rev_v.setText(self.fmt_da(total_rev))
        self.kpi_ord_v.setText(str(count))
        self.kpi_avg_v.setText(self.fmt_da(avg))
        self.kpi_spl_v.setText(f"{self.fmt_da(cnt_rev)} / {self.fmt_da(qr_rev)}")

        counts: dict[str, int] = {}
        for o in rows:
            for it in split_order_items(o.get("items")):
                counts[it["name"]] = counts.get(it["name"], 0) + it["qty"]

        while self.top_dishes_box.count():
            item = self.top_dishes_box.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for rank, (dname, dqty) in enumerate(sorted(counts.items(), key=lambda x: x[1], reverse=True)[:8], 1):
            row_f = QFrame()
            row_f.setObjectName("CartRow")
            rl = QHBoxLayout(row_f)
            rl.setContentsMargins(12, 8, 12, 8)
            rl.addWidget(QLabel(f"<b style='color:#d4b06a;'>#{rank}</b>  {dname}"))
            rl.addStretch()
            lbl_q = QLabel(f"{dqty}")
            lbl_q.setStyleSheet("color: #ebd094; font-weight: 800;")
            rl.addWidget(lbl_q)
            self.top_dishes_box.addWidget(row_f)

        self.tbl_sales.setRowCount(len(rows))
        for r, o in enumerate(rows):
            self.tbl_sales.setRowHeight(r, 42)
            is_cnt = o["table_number"] == 0 or o.get("order_type") == "comptoir"
            ch_txt = "Comptoir" if is_cnt else f"Table {o['table_number']}"
            self.tbl_sales.setItem(r, 0, QTableWidgetItem(f"#{o['id']}"))
            self.tbl_sales.setItem(r, 1, QTableWidgetItem(str(o["created_at"])))
            self.tbl_sales.setItem(r, 2, QTableWidgetItem(ch_txt))
            self.tbl_sales.setItem(r, 3, QTableWidgetItem(str(o["items"])))
            self.tbl_sales.setItem(r, 4, QTableWidgetItem(self.tr_text(f"st_{o['status']}")))
            tot_item = QTableWidgetItem(self.fmt_da(o["total_price"]))
            tot_item.setForeground(QColor("#ebd094"))
            self.tbl_sales.setItem(r, 5, tot_item)

    def export_sales_csv(self):
        rows = self._filtered_sales()
        default_name = os.path.join(os.path.expanduser("~"), f"paradise_ventes_{datetime.now().strftime('%Y-%m-%d')}.csv")
        path, _ = QFileDialog.getSaveFileName(self, self.tr_text("btn_export_csv"), default_name, "CSV Files (*.csv)")
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["ID", "Date", "Canal", "Table", "Articles", "Statut", "Total_DA"])
            for o in rows:
                is_cnt = o["table_number"] == 0 or o.get("order_type") == "comptoir"
                writer.writerow([
                    o["id"], o["created_at"], "Comptoir" if is_cnt else "Table_QR",
                    o["table_number"], o["items"], o["status"], o["total_price"]
                ])
        QMessageBox.information(self, "Export CSV", f"Fichier enregistré :\n{path}")

    def open_floating_calculator(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr_text("btn_calc_f2"))
        dlg.setFixedSize(440, 560)
        lay = QVBoxLayout(dlg)
        calc = TactileCalculatorWidget(self.tr_text, self.cart_total(), dlg)
        lay.addWidget(calc)
        dlg.exec()

    def open_change_for_cart(self):
        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr_text("calc_change_tab"))
        dlg.setFixedSize(440, 560)
        lay = QVBoxLayout(dlg)
        calc = TactileCalculatorWidget(self.tr_text, self.cart_total(), dlg)
        calc.set_order_total(self.cart_total(), open_change_tab=True)
        lay.addWidget(calc)
        dlg.exec()

    def _receipt_html(self, receipt: dict) -> str:
        esc = html.escape
        ch_txt = "COMPTOIR / EMPORTER" if receipt["table_number"] == 0 else f"TABLE N° {receipt['table_number']:02d}"
        rows = []
        if receipt.get("items_lines"):
            for c in receipt["items_lines"]:
                rows.append((c["qty"], c["name"], [], c.get("price", 0) * c["qty"]))
        else:
            for it in split_order_items(receipt.get("items_str", "")):
                rows.append((it["qty"], it["name"], it["options"], None))
        body = []
        for qty, name, opts, amount in rows:
            amt = f"{int(round(amount))} DA" if amount is not None else ""
            body.append(
                f"<tr><td style='padding-top:3px;'><b>{qty}×</b> {esc(name)}</td>"
                f"<td align='right' style='padding-top:3px; white-space:nowrap;'>{amt}</td></tr>"
            )
            for opt in opts:
                body.append(f"<tr><td colspan='2' style='padding-left:12px; font-size:8pt;'>+ {esc(opt)}</td></tr>")
        note = f"<p style='margin:6px 0; font-size:8.5pt;'><b>Note :</b> {esc(receipt['notes'])}</p>" if receipt.get("notes") else ""
        return f"""
        <html><body style="font-family:'DejaVu Sans Mono','DejaVu Sans',monospace; font-size:9pt; color:#000;">
          <div align="center">
            <img src="paradise-crest" width="64" height="77"/><br/>
            <span style="font-family:'{self._brand_family}', serif; font-size:15pt; font-weight:bold; letter-spacing:3px;">PARADISE</span><br/>
            <span style="font-size:8pt; letter-spacing:2px;">RESTAURANT · TLEMCEN</span><br/>
            <span style="font-size:8pt;">Tél : 054123455 · Cuisine 100 % halal</span>
          </div>
          <hr/>
          <p style="margin:2px 0;"><b>Ticket #{esc(str(receipt['id']))}</b> — {esc(ch_txt)}<br/>
          <span style="font-size:8pt;">{esc(str(receipt['created_at']))}</span></p>
          <hr/>
          <table width="100%" cellspacing="0" cellpadding="0">{''.join(body)}</table>
          {note}
          <hr/>
          <table width="100%"><tr><td><b style="font-size:11pt;">TOTAL TTC</b></td>
          <td align="right"><b style="font-size:11pt;">{int(round(receipt['total_price']))} DA</b></td></tr></table>
          <hr/>
          <p align="center" style="font-size:8.5pt;">{esc(self.tr_text('receipt_thanks'))}<br/>شكراً لزيارتكم</p>
        </body></html>"""

    def _receipt_document(self, receipt: dict) -> QTextDocument:
        doc = QTextDocument()
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl("paradise-crest"), crest_image(154))
        doc.setHtml(self._receipt_html(receipt))
        return doc

    @property
    def _brand_family(self) -> str:
        return QApplication.instance().property("paradise_brand_family") or "DejaVu Serif"

    def show_receipt_dialog(self, receipt: dict):
        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr_text("receipt_preview"))
        dlg.setFixedWidth(400)
        lay = QVBoxLayout(dlg)

        viewer = QTextEdit()
        viewer.setReadOnly(True)
        viewer.setStyleSheet("background: #ffffff; color: #111111; border-radius: 8px; padding: 10px;")
        viewer.setDocument(self._receipt_document(receipt))
        viewer.setMinimumHeight(460)
        lay.addWidget(viewer)

        btn_row = QHBoxLayout()
        b_close = QPushButton(self.tr_text("btn_close"))
        b_close.clicked.connect(dlg.close)
        b_print = QPushButton(self.tr_text("btn_print"))
        b_print.setObjectName("GoldBtn")

        def do_print():
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setPageSize(QPageSize(QSizeF(80, 297), QPageSize.Unit.Millimeter, "Ticket 80mm"))
            printer.setPageMargins(QMarginsF(3, 3, 3, 3), QPageLayout.Unit.Millimeter)
            pdlg = QPrintDialog(printer, dlg)
            if pdlg.exec() == QDialog.DialogCode.Accepted:
                self._receipt_document(receipt).print_(printer)

        b_print.clicked.connect(do_print)
        btn_row.addWidget(b_close)
        btn_row.addWidget(b_print)
        lay.addLayout(btn_row)
        dlg.exec()

    # ---------------------------------------------------------- signed table QR codes
    def open_regenerate_qr_dialog(self):
        import generate_qr_codes as gq  # lazy: pulls in the qrcode package

        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr_text("regen_title"))
        dlg.setMinimumWidth(700)
        lay = QVBoxLayout(dlg)
        lay.setSpacing(12)

        title = QLabel(self.tr_text("regen_title"))
        title.setObjectName("PanelTitle")
        lay.addWidget(title)
        desc = QLabel(self.tr_text("regen_desc"))
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #b4c0bc; font-size: 13px;")
        lay.addWidget(desc)

        row = QHBoxLayout()
        row.addWidget(QLabel(self.tr_text("regen_table")))
        combo = QComboBox()
        for n in range(ts.TABLE_MIN, ts.TABLE_MAX + 1):
            combo.addItem(f"Table {n:02d}", n)
        row.addWidget(combo, 1)
        lay.addLayout(row)

        preview = QLabel()
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setMinimumHeight(430)
        preview.setStyleSheet("background: #0e1513; border: 1px solid rgba(212,176,106,0.3); border-radius: 12px;")
        lay.addWidget(preview)

        status = QLabel()
        status.setWordWrap(True)
        status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        status.setStyleSheet("color: #ebd094; font-size: 12.5px;")
        lay.addWidget(status)

        base_url = self.store.public_base_url()

        def show_card():
            n = combo.currentData()
            path = gq.card_path(n)
            if not os.path.exists(path):
                path = gq.save_card(n, base_url)
            pm = QPixmap(path)
            dpr = self.devicePixelRatioF()
            scaled = pm.scaled(int(300 * dpr), int(425 * dpr), Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            preview.setPixmap(scaled)

        def do_regenerate():
            n = combo.currentData()
            msg = self.tr_text("regen_confirm").replace("{n}", str(n))
            if QMessageBox.question(dlg, self.tr_text("regen_title"), msg) != QMessageBox.StandardButton.Yes:
                return
            try:
                res = self.store.regenerate_table(n)
                gq.save_card(n, base_url)
                # Rebuild the single sheet: tables 1-32 + card 33 « ACCÈS CAISSIER ».
                all_t = list(range(ts.TABLE_MIN, ts.TABLE_MAX + 1))
                gq.build_pdf(all_t, base_url, self.store.staff_key)
                gq.build_html(all_t, base_url, self.store.staff_key)
            except Exception as e:
                status.setText(self.tr_text("regen_fail").replace("{err}", str(e)))
                return
            show_card()
            env = res.get("versions_env") or ts.versions_env_string()
            status.setText(
                self.tr_text("regen_done").replace("{n}", str(n)) + "\n"
                + self.tr_text("regen_env").replace("{env}", env)
            )
            self.chime.play()

        def do_print_card():
            n = combo.currentData()
            printer = QPrinter(QPrinter.PrinterMode.HighResolution)
            printer.setPageSize(QPageSize(QPageSize.PageSizeId.A6))
            printer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
            if QPrintDialog(printer, dlg).exec() == QDialog.DialogCode.Accepted:
                img = QImage(gq.card_path(n))
                painter = QPainter(printer)
                page = printer.pageRect(QPrinter.Unit.DevicePixel)
                target = QRectF(0, 0, page.width(), page.height())
                ratio = min(target.width() / img.width(), target.height() / img.height())
                w, h = img.width() * ratio, img.height() * ratio
                painter.drawImage(QRectF((target.width() - w) / 2, (target.height() - h) / 2, w, h), img)
                painter.end()

        combo.currentIndexChanged.connect(lambda _: show_card())

        btns = QHBoxLayout()
        b_regen = QPushButton(self.tr_text("regen_btn"))
        b_regen.setObjectName("CrimsonBtn")
        b_regen.setMinimumHeight(42)
        b_regen.clicked.connect(do_regenerate)
        b_print = QPushButton(self.tr_text("btn_print_card"))
        b_print.setObjectName("GoldBtn")
        b_print.setMinimumHeight(42)
        b_print.clicked.connect(do_print_card)
        b_folder = QPushButton(self.tr_text("btn_open_folder"))
        b_folder.setMinimumHeight(42)
        b_folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(gq.OUT_DIR)))
        b_close = QPushButton(self.tr_text("btn_close"))
        b_close.setMinimumHeight(42)
        b_close.clicked.connect(dlg.close)
        for b in (b_regen, b_print, b_folder, b_close):
            btns.addWidget(b)
        lay.addLayout(btns)

        show_card()
        dlg.exec()

    def _apply_paradise_qss(self):
        self.setStyleSheet("""
            QMainWindow, QDialog {
                background-color: #0e1513;
                color: #f4f1ea;
                font-family: 'Plus Jakarta Sans', 'Noto Sans Arabic', 'DejaVu Sans', sans-serif;
            }
            QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {
                background-color: #0e1513;
            }
            QFrame#TopBar {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #141e1b, stop:1 #0e1513);
                border-bottom: 1px solid rgba(212, 176, 106, 0.45);
            }
            QLabel#BrandCrest {
                background: transparent;
                border: none;
            }
            QPushButton#QrBtn {
                background-color: rgba(212, 176, 106, 0.10);
                border: 1px solid rgba(212, 176, 106, 0.6);
                color: #ebd094;
                font-weight: 800;
            }
            QPushButton#QrBtn:hover {
                background-color: rgba(212, 176, 106, 0.22);
            }
            QPushButton#HomeNavBtn {
                background-color: rgba(212, 176, 106, 0.16);
                border: 1px solid #d4b06a;
                border-radius: 10px;
                color: #ebd094;
                font-size: 14px;
                font-weight: 800;
                padding: 8px 16px;
            }
            QPushButton#HomeNavBtn:hover {
                background-color: #d4b06a;
                color: #111816;
            }
            QLabel#BrandEmblem {
                background-color: #1b2824;
                border: 2px solid #d4b06a;
                border-radius: 10px;
                color: #d4b06a;
                font-family: 'DejaVu Serif', Georgia, serif;
                font-size: 22px;
                font-weight: bold;
            }
            QLabel#BrandTitle {
                color: #d4b06a;
                font-family: 'Cinzel', 'DejaVu Serif', Georgia, serif;
                font-size: 18px;
                font-weight: bold;
                letter-spacing: 1px;
            }
            QLabel#BrandSub {
                color: #b4c0bc;
                font-size: 11px;
                font-weight: 700;
            }
            QLabel#StatusPill {
                background-color: #1b2824;
                border: 1px solid rgba(212, 176, 106, 0.25);
                border-radius: 14px;
                padding: 6px 14px;
                color: #2ecc71;
                font-weight: 700;
                font-size: 12px;
            }
            QFrame#AlertBar {
                background-color: rgba(243, 156, 18, 0.22);
                border-bottom: 1px solid #f39c12;
            }
            QFrame#WelcomeHero {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1c2c27, stop:1 #121c19);
                border: 1px solid rgba(212, 176, 106, 0.42);
                border-radius: 18px;
            }
            QPushButton#HubCard {
                background-color: #182420;
                border: 1px solid rgba(212, 176, 106, 0.28);
                border-radius: 16px;
                text-align: left;
            }
            QPushButton#HubCard:hover {
                background-color: #21322c;
                border: 2px solid #d4b06a;
            }
            QFrame#PanelCard {
                background-color: #141e1b;
                border: 1px solid rgba(212, 176, 106, 0.22);
                border-radius: 16px;
            }
            QFrame#TicketPanel {
                background-color: #182420;
                border: 1px solid rgba(212, 176, 106, 0.5);
                border-radius: 16px;
            }
            QLabel#PanelTitle {
                color: #d4b06a;
                font-size: 15px;
                font-weight: 800;
                letter-spacing: 0.6px;
            }
            QFrame#CalcScreen {
                background-color: #0e1513;
                border: 1px solid rgba(212, 176, 106, 0.28);
                border-radius: 12px;
            }
            QFrame#CartRow {
                background-color: #111917;
                border: 1px solid rgba(212, 176, 106, 0.18);
                border-radius: 10px;
            }
            QFrame#OrderCard_pending {
                background-color: #1e2d28;
                border: 1px solid rgba(243, 156, 18, 0.45);
                border-left: 5px solid #f39c12;
                border-radius: 12px;
            }
            QFrame#OrderCard_preparing {
                background-color: #1e2d28;
                border: 1px solid rgba(56, 189, 248, 0.45);
                border-left: 5px solid #38bdf8;
                border-radius: 12px;
            }
            QFrame#OrderCard_ready {
                background-color: #1e2d28;
                border: 1px solid rgba(46, 204, 113, 0.5);
                border-left: 5px solid #2ecc71;
                border-radius: 12px;
            }
            QFrame#OrderCard_pending[fresh="true"], QFrame#OrderCard_preparing[fresh="true"], QFrame#OrderCard_ready[fresh="true"] {
                background-color: #26392f;
                border: 2px solid #ebd094;
                border-left: 5px solid #ebd094;
            }
            QPushButton {
                background-color: #22322d;
                border: 1px solid rgba(212, 176, 106, 0.25);
                border-radius: 9px;
                color: #f4f1ea;
                padding: 7px 14px;
                font-weight: 700;
                font-size: 13px;
            }
            QPushButton:hover {
                border-color: #d4b06a;
                background-color: #293c36;
            }
            QPushButton:checked {
                background-color: rgba(212, 176, 106, 0.24);
                border-color: #d4b06a;
                color: #ebd094;
            }
            QPushButton#GoldBtn {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #f3dfa6, stop:0.3 #d4b06a, stop:0.58 #a8833f, stop:0.8 #ebd094, stop:1 #b8924a);
                border: 1px solid #ebd094;
                color: #2e2208;
                font-weight: 800;
            }
            QPushButton#GoldBtn:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                    stop:0 #fbeccb, stop:0.35 #e2c07c, stop:0.65 #b8924a, stop:1 #ebd094);
            }
            QPushButton#EmeraldBtn {
                background-color: rgba(46, 204, 113, 0.18);
                border: 1px solid rgba(46, 204, 113, 0.5);
                color: #2ecc71;
            }
            QPushButton#CrimsonBtn {
                background-color: rgba(231, 76, 60, 0.18);
                border: 1px solid rgba(231, 76, 60, 0.5);
                color: #ff7b6b;
            }
            QPushButton#DishTile {
                background-color: #21312c;
                border: 1px solid rgba(212, 176, 106, 0.3);
                border-radius: 12px;
                color: #f4f1ea;
                font-size: 13.5px;
                font-weight: 700;
                padding: 12px;
            }
            QPushButton#DishTile:hover {
                background-color: #2b4039;
                border: 2px solid #d4b06a;
                color: #ebd094;
            }
            QPushButton#DishTileDisabled {
                background-color: #141c1a;
                border: 1px solid rgba(231, 76, 60, 0.3);
                border-radius: 12px;
                color: #7c8c87;
            }
            QPushButton[calcRole="eq"] {
                background-color: #d4b06a;
                color: #111816;
                font-size: 19px;
            }
            QPushButton[calcRole="op"] {
                color: #d4b06a;
                font-size: 18px;
            }
            QPushButton[calcRole="clr"] {
                background-color: rgba(231, 76, 60, 0.2);
                color: #ff7b6b;
                font-size: 18px;
            }
            QPushButton[calcRole="num"] {
                font-size: 18px;
            }
            QLineEdit, QComboBox, QDoubleSpinBox {
                background-color: #0e1513;
                border: 1px solid rgba(212, 176, 106, 0.3);
                border-radius: 9px;
                color: #f4f1ea;
                padding: 7px 12px;
                font-size: 13.5px;
            }
            QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus {
                border-color: #d4b06a;
            }
            QTableWidget {
                background-color: #121c19;
                border: 1px solid rgba(212, 176, 106, 0.2);
                border-radius: 10px;
                gridline-color: rgba(255, 255, 255, 0.06);
                color: #f4f1ea;
                font-size: 13.5px;
            }
            QHeaderView::section {
                background-color: #0e1513;
                color: #d4b06a;
                font-weight: 800;
                padding: 10px;
                border: none;
                border-bottom: 1px solid rgba(212, 176, 106, 0.3);
            }
            QScrollArea {
                background: transparent;
            }
        """)

    def closeEvent(self, event):
        self.sync_worker.stop()
        event.accept()


def main():
    parser = argparse.ArgumentParser(description="Paradise Restaurant Native PySide6 Cashier POS")
    parser.add_argument("--cloud", action="store_true", help="Sync with Render Cloud API instead of local SQLite")
    parser.add_argument("--url", default=DEFAULT_CLOUD_URL, help="Custom Render cloud URL")
    parser.add_argument("--fullscreen", action="store_true", help="Launch in fullscreen POS kiosk mode")
    parser.add_argument("--no-intro", action="store_true", help="Skip cinematic entrance animation")
    parser.add_argument("--staff-key", default=None,
                        help="Staff key for --cloud (default: PARADISE_STAFF_KEY or table_secrets.json)")
    args = parser.parse_args()

    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("Paradise Cashier POS")
    if os.path.exists(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))
    if os.path.isdir(FONT_DIR):
        for fname in sorted(os.listdir(FONT_DIR)):
            if fname.lower().endswith(".ttf"):
                fid = QFontDatabase.addApplicationFont(os.path.join(FONT_DIR, fname))
                fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
                if fams and fname.startswith("Cinzel"):
                    app.setProperty("paradise_brand_family", fams[0])

    store = POSDataStore(cloud_url=args.url if args.cloud else None, staff_key=args.staff_key)
    win = ParadisePOSMainWindow(store, play_intro=not args.no_intro)
    if args.fullscreen:
        win.showFullScreen()
    else:
        win.showMaximized()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
