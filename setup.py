from pathlib import Path

from setuptools import find_packages, setup

setup(
    name="linuxmon",
    version="1.0.0",
    description="A production-grade Linux system monitoring daemon with Telegram and email alerts",
    long_description=(Path(__file__).parent / "README.md").read_text(encoding="utf-8"),
    long_description_content_type="text/markdown",
    author="Daniil Nikolenko",
    author_email="daniil.nikolenko2006@gmail.com",
    url="https://github.com/yourusername/linuxmon",
    license="MIT",
    packages=find_packages(exclude=["tests*"]),
    python_requires=">=3.10",
    install_requires=[
        "psutil>=5.9.0",
        "PyYAML>=6.0",
        "requests>=2.28.0",
    ],
    extras_require={
        "dev": [
            "pytest>=7.4",
            "pytest-cov>=4.1",
        ],
    },
    entry_points={
        "console_scripts": [
            "linuxmon=linuxmon.daemon:main",
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "License :: OSI Approved :: MIT License",
        "Operating System :: POSIX :: Linux",
        "Topic :: System :: Monitoring",
        "Environment :: No Input/Output (Daemon)",
        "Development Status :: 5 - Production/Stable",
    ],
    keywords=["monitoring", "daemon", "linux", "systemd", "psutil", "alerts"],
)
