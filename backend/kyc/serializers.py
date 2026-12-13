import base64
import binascii
import re

from rest_framework import serializers

MAX_SELFIE_BYTES = 1_500_000
MIN_SELFIE_BYTES = 1_000
DATA_URL_PREFIX = re.compile(r"^data:image/[a-zA-Z+]+;base64,")


class ProfileSerializer(serializers.Serializer):
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    date_of_birth = serializers.DateField()
    phone = serializers.RegexField(r"^\+?[0-9]{7,15}$", error_messages={"invalid": "Enter a valid phone number."})

    def validate_first_name(self, value):
        return value.strip()

    def validate_last_name(self, value):
        return value.strip()


class IdentitySerializer(serializers.Serializer):
    id_type = serializers.ChoiceField(choices=["bvn", "nin"])
    id_number = serializers.RegexField(r"^\d{11}$", error_messages={"invalid": "Enter the 11-digit number."})


class IdNumberSerializer(serializers.Serializer):
    id_number = serializers.RegexField(r"^\d{11}$", error_messages={"invalid": "Enter the 11-digit number."})


class BiometricsSerializer(IdNumberSerializer):
    selfie_image = serializers.CharField(trim_whitespace=True, help_text="Base64 JPEG/PNG (data: prefix allowed).")

    def validate_selfie_image(self, value):
        value = DATA_URL_PREFIX.sub("", value)
        try:
            raw = base64.b64decode(value, validate=True)
        except (binascii.Error, ValueError):
            raise serializers.ValidationError("The selfie must be a base64-encoded image.")
        if not MIN_SELFIE_BYTES <= len(raw) <= MAX_SELFIE_BYTES:
            raise serializers.ValidationError("The selfie must be between 1 KB and 1.5 MB.")
        if not (raw.startswith(b"\xff\xd8\xff") or raw.startswith(b"\x89PNG")):
            raise serializers.ValidationError("The selfie must be a JPEG or PNG image.")
        return value  # Dojah wants raw base64 without the data: prefix
