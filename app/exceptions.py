"""Доменные ошибки. Сервисы кидают их, а в HTTP-коды они превращаются в main.py."""


class AppError(Exception):
    pass


class NicknameTakenError(AppError):
    pass


class InvalidCredentialsError(AppError):
    pass


class InvalidTokenError(AppError):
    pass


class UserNotFoundError(AppError):
    pass
