"""Re-export all ORM models so SQLAlchemy Base.metadata discovers every table."""

from app.models.audit import AuditLog
from app.models.auth import LoginAttempt, RateLimitEvent
from app.models.catalog import Category, Product
from app.models.collaboration import CollaborationInquiry
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.promo import Promo, promo_products, promo_sessions
from app.models.review import Review
from app.models.setting import AppSetting
from app.models.site import BankAccount, WhatsAppContact
from app.models.workshop import GalleryMoment, WorkshopRegistration, WorkshopSession

__all__ = [
    "AppSetting", "AuditLog", "BankAccount", "Category", "CollaborationInquiry", "Customer",
    "GalleryMoment", "LoginAttempt", "Order", "OrderItem", "Product", "Promo", "RateLimitEvent",
    "Review", "WhatsAppContact", "WorkshopRegistration", "WorkshopSession",
    "promo_products", "promo_sessions",
]
