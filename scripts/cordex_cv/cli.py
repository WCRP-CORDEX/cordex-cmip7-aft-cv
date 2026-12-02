from . import create_cv, create_domain_id, create_json_schema
from .driving_cvs import update_driving_cvs as refresh_driving_cvs


def cv():
    print("creating CV")
    create_cv()


def domain_id():
    print("creating domain_id")
    create_domain_id()


def update_driving_cvs():
    print("updating driving CVs from CMIP7")
    refresh_driving_cvs()


def json_schema():
    print("creating json schema")
    create_json_schema()
