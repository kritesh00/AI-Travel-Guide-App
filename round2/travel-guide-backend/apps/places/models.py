import uuid

from django.conf import settings
from django.db import models


class Place(models.Model):
    """A verified place. AI-written content is cached here by google_place_id."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    google_place_id = models.CharField(max_length=255, unique=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=500, blank=True)
    lat = models.FloatField()
    lng = models.FloatField()
    description = models.TextField(blank=True)
    history = models.TextField(blank=True)
    architecture = models.TextField(blank=True)
    significance = models.TextField(blank=True)
    visitor_info = models.TextField(blank=True)
    facts = models.JSONField(default=list, blank=True)
    content_generated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Identification(models.Model):
    """One uploaded photo. Also acts as the async job record (job_id == id)."""

    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        NEEDS_CONFIRMATION = "needs_confirmation"
        COMPLETED = "completed"
        FAILED = "failed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="identifications")
    place = models.ForeignKey(Place, null=True, blank=True, on_delete=models.SET_NULL, related_name="identifications")
    image_key = models.CharField(max_length=255)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    confidence = models.FloatField(null=True, blank=True)
    candidates = models.JSONField(default=list, blank=True)
    selected_index = models.PositiveSmallIntegerField(null=True, blank=True)
    gps_lat = models.FloatField(null=True, blank=True)
    gps_lng = models.FloatField(null=True, blank=True)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "-created_at"])]

    def __str__(self):
        return f"{self.id} ({self.status})"
