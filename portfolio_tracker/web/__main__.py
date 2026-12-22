import os
from sqlalchemy.exc import SQLAlchemyError

from . import configure_file_logging, create_app


def main():
    logger = configure_file_logging()
    host = os.getenv("FLASK_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_PORT", "5000"))

    try:
        app = create_app()
    except (SQLAlchemyError, ValueError) as err:
        logger.exception("Unable to start web server due to database error: %s", err)
        print(
            "Unable to connect to the database. Please check your database settings "
            "and ensure MySQL is running."
        )
        return

    app.run(host=host, port=port, debug=False)


if __name__ == "__main__":
    main()
