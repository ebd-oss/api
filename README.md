# The REST-API setup for Emergency Bangladesh

## About Emergency Bangladesh

Emergency Bangladesh is an open source initiative focused on connecting people, resources, institutions, and emergency services during crises. Learn more at [emergencybd.com](https://emergencybd.com) or email us at [inquiry@emergencybd.com](mailto:inquiry@emergencybd.com).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) before contributing.

## License

Licensed under the **Emergency Bangladesh Non-Commercial Research and Study License**.

Commercial use requires explicit written permission from the copyright holder.

## Development setup

- Create virtual environment & sync dependencies via uv: `uv sync`
- Copy environment: `cp .env.example .env` and configure
- Start server: `uvicorn app:app --reload`
