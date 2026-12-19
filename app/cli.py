"""Database bootstrap and management CLI commands.

    flask --app run init-db
    flask --app run create-admin --email admin@uni.edu --name "Admin"
    flask --app run rebuild-embeddings
    flask --app run seed-demo
"""
from __future__ import annotations

import getpass
import os

import click
from flask import Flask, current_app

from .database.connection import get_db, init_db, query_value
from .database.repositories import misc as misc_repo
from .database.repositories import users as users_repo
from .services import reference_data


def bootstrap_database() -> None:
    """Idempotent: create tables, seed configured campus locations and settings, optional env admin."""
    conn = get_db()
    init_db(conn)
    campus = reference_data.campus_config()
    if not query_value("SELECT COUNT(*) FROM locations", default=0):
        for loc in campus.get("locations", []):
            misc_repo.create_location(loc["name"], loc.get("kind", "other"), loc.get("latitude"),
                                      loc.get("longitude"), loc.get("description"))
    if misc_repo.get_setting("campus") is None:
        misc_repo.set_setting("campus", {
            "name": campus.get("campus_name", "Main Campus"),
            "latitude": campus.get("center", {}).get("latitude"),
            "longitude": campus.get("center", {}).get("longitude"),
            "zoom": campus.get("zoom", 17),
        })
    email, password = os.environ.get("ADMIN_EMAIL"), os.environ.get("ADMIN_PASSWORD")
    if email and password and not users_repo.list_admin_ids() and not users_repo.email_exists(email):
        from .services.auth_service import hash_password

        users_repo.create(os.environ.get("ADMIN_NAME", "Campus Administrator"), email, hash_password(password),
                          role="admin")
        current_app.logger.info("Created admin account %s from environment", email)


def register_cli(app: Flask) -> None:
    @app.cli.command("init-db")
    def init_db_cmd():
        """Create tables and seed campus locations."""
        bootstrap_database()
        click.echo("Database ready at " + str(current_app.config["DATABASE"]))

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--name", default="Campus Administrator")
    def create_admin(email, name):
        """Create an administrator account (password is prompted, never passed on the command line)."""
        from .services.auth_service import hash_password
        from .services.validators import password_problems

        if users_repo.email_exists(email):
            raise click.ClickException("A user with this email already exists.")
        password = getpass.getpass("Password: ")
        problem = password_problems(password)
        if problem:
            raise click.ClickException(problem)
        if password != getpass.getpass("Confirm password: "):
            raise click.ClickException("Passwords do not match.")
        users_repo.create(name, email, hash_password(password), role="admin")
        click.echo(f"Admin {email} created.")

    @app.cli.command("rebuild-embeddings")
    def rebuild_embeddings():
        """Recompute all text/image embeddings and AI matches."""
        from .services.matching_service import rebuild_all

        stats = rebuild_all(notify=False)
        click.echo(f"Re-indexed {stats['items']} items (text: {stats['text']}, image: {stats['image']}); "
                   f"{stats['matches']} new matches.")

    @app.cli.command("seed-demo")
    @click.option("--reset", is_flag=True, help="Delete the existing database first.")
    def seed_demo(reset):
        """Load clearly-labelled demo accounts and reports (for supervisor demos)."""
        from .demo_seed import run_seed

        run_seed(reset=reset)
