from flask import Blueprint

auth = Blueprint("auth", __name__)

from app.features.auth import routes

