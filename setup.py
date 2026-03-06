from setuptools import setup, find_packages

setup(
    name="dm-orchestrator",
    version="1.0.0",
    author="Eduardo Muniz Alves",
    author_email="contato@dmtechnology.com.br",
    description="Sistema de Orquestração Avançada de Modelos de IA",
    long_description=open("README.md", encoding="utf-8").read(),
    long_description_content_type="text/markdown",
    url="https://github.com/dmtechsoftwares-sudo/DM-Orchestrator",
    packages=find_packages(),
    python_requires=">=3.9",
    install_requires=[
        "openai>=1.0.0",
        "requests>=2.28.0",
    ],
    classifiers=[
        "Programming Language :: Python :: 3",
        "License :: OSI Approved :: Apache Software License",
        "Operating System :: OS Independent",
        "Topic :: Scientific/Engineering :: Artificial Intelligence",
    ],
)
