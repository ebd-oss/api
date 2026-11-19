# The REST-API setup for Emergency Bangladesh

## About Emergency Bangladesh

Emergency Bangladesh is an open source initiative focused on connecting people, resources, institutions, and emergency services during crises. Learn more at [emergencybd.com](https://emergencybd.com) or email us at [inquiry@emergencybd.com](mailto:inquiry@emergencybd.com).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) before contributing.

## License

Licensed under the **Emergency Bangladesh Non-Commercial Research and Study License**.

Commercial use requires explicit written permission from the copyright holder.

## Development setup

1. Create virtual environment: `python -m venv .venv && source .venv/bin/activate`
2. Install dependencies: `pip install -r requirements-dev.txt`
3. Copy environment: `cp .env.example .env` and configure
4. Run migrations: `alembic upgrade head`
5. Start server: `uvicorn app:app --reload`
