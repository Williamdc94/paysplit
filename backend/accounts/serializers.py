from django.contrib.auth import password_validation
from django.contrib.auth.models import update_last_login
from rest_framework import serializers, status
from rest_framework.exceptions import APIException
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenObtainSerializer
from rest_framework_simplejwt.settings import api_settings as jwt_settings

from .models import User, normalize_email


class EmailNotVerified(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_detail = "Verify your email address before signing in."
    default_code = "email_not_verified"


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "phone",
            "country",
            "pay_day",
            "automation_enabled",
            "employer",
            "expected_salary",
            "kyc_status",
            "email_verified",
            "date_joined",
        ]
        read_only_fields = ["id", "email", "kyc_status", "email_verified", "date_joined"]

    def validate_expected_salary(self, value):
        if value is not None and (not isinstance(value, int) or value <= 0):
            raise serializers.ValidationError("Enter a positive amount in kobo.")
        return value

    def validate_employer(self, value):
        return value.strip()


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, trim_whitespace=False, style={"input_type": "password"})

    class Meta:
        model = User
        fields = ["email", "password", "first_name", "last_name", "phone", "country"]

    def validate_email(self, value):
        value = normalize_email(value)
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("An account with this email already exists.")
        return value

    def validate(self, attrs):
        candidate = User(email=attrs.get("email"), first_name=attrs.get("first_name", ""),
                         last_name=attrs.get("last_name", ""))
        password_validation.validate_password(attrs["password"], candidate)
        return attrs

    def create(self, validated_data):
        return User.objects.create_user(**validated_data)


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField()

    def validate_email(self, value):
        return normalize_email(value)


class VerifyEmailSerializer(EmailSerializer):
    code = serializers.RegexField(r"^\d{6}$", error_messages={"invalid": "Enter the 6-digit code."})


class LoginSerializer(TokenObtainPairSerializer):
    """JWT login that refuses users whose email is not verified yet."""

    def validate(self, attrs):
        attrs[self.username_field] = normalize_email(attrs.get(self.username_field))
        data = TokenObtainSerializer.validate(self, attrs)  # authenticates, sets self.user
        if not self.user.email_verified:
            raise EmailNotVerified()
        refresh = self.get_token(self.user)
        data["refresh"] = str(refresh)
        data["access"] = str(refresh.access_token)
        if jwt_settings.UPDATE_LAST_LOGIN:
            update_last_login(None, self.user)
        data["user"] = UserSerializer(self.user).data
        return data


class LogoutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_current_password(self, value):
        if not self.context["request"].user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate_new_password(self, value):
        password_validation.validate_password(value, self.context["request"].user)
        return value
