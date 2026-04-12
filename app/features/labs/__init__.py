from flask import Blueprint

labs = Blueprint("labs", __name__)

from app.features.labs import routes

