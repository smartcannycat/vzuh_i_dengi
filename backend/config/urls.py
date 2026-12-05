from django.db import DatabaseError, connection
from django.urls import path
from ninja import NinjaAPI, Schema

from backend.api.orders import router as orders_router

api = NinjaAPI(title="Вжух и Суши")


class Health(Schema):
    database: str


@api.get("/health", response={200: Health, 503: Health})
def health(request):
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return 503, {"database": "unavailable"}
    return 200, {"database": "ok"}


api.add_router("/v1/orders", orders_router)

urlpatterns = [path("api/", api.urls)]
