from flask import Blueprint

main = Blueprint("main", __name__)

from app.features.notes import routes

