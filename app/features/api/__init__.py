from flask import Blueprint

api = Blueprint("api", __name__)

from app.features.api import routes

