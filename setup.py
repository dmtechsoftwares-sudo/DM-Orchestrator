from setuptools import setup, find_packages

setup(
    name="dm-orchestrator",
    version="2.0.0",
    author="Eduardo Muniz Alves",
    author_email="contato@dmtechnology.com.br",
    description="Sistema de Orquestração Avançada de Modelos de IA",
    long_description=open("README.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    url="https://github.com/dmtechsoftwares-sudo/DM-Orchestrator",
    packages=find_packages(),
    python_requires=">=3.11",
    install_requires=[
        "openai>=1.30.0",
        "requests>=2.31.0",
    ],
    extras_require={
        "vector": ["chromadb>=0.6.0"],
        "api": [
            "fastapi>=0.115.0",
            "uvicorn[standard]>=0.34.0",
            "pydantic-settings>=2.7.0",
            "python-dotenv>=1.0.1",
            "httpx>=0.28.0",
        ],
        "agents": ["pypdf>=5.0.0"],
        "all": [
            "chromadb>=0.6.0",
            "fastapi>=0.115.0",
            "uvicorn[standard]>=0.34.0",
            "pydantic-settings>=2.7.0",
            "python-dotenv>=1.0.1",
            "httpx>=0.28.0",
            "pypdf>=5.0.0",
        ],
        "dev": [
            "pytest>=8.3.0",
            "pytest-asyncio>=0.24.0",
            "pytest-cov>=6.0.0",
            "ruff>=0.9.0",
            "mypy>=1.14.0",
        ],
    },
    classifiers=[
        "Development Status :: 4 - Beta",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "License :: OSI Approved :: Apache Software License",
        "Operating System :: OS Independent",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
    ],
    entry_points={
        "console_scripts": [
            "dm-orchestrator=dm_orchestrator.__main__:main",
        ],
    },
)

