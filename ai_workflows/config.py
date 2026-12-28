"""
Configuration loading for Zensical AI-assisted documentation system.

This module provides production-ready configuration management for the three-workflow
pipeline (consistency checker, alt text suggestion, headings check). It enforces
fail-fast semantics with clear error messages and strict validation.

Functions:
    load_config: Load and validate ai-workflows.yaml configuration
    load_glossary: Load and validate glossary YAML file

Design principles:
    - Single source of truth: ai-workflows.yaml points to all config files
    - Fail fast: validation errors raise immediately with clear messages
    - Opt-in discovery: only files explicitly listed are processed
    - No mocking: pure file I/O (testable in isolation)
"""

import os
from pathlib import Path
from typing import Any, Dict

import yaml


def load_config(config_path: str) -> Dict[str, Any]:
    """
    Load and validate ai-workflows.yaml configuration file.

    This function reads the workflow discovery configuration, validates YAML syntax,
    and enforces structural requirements for all three workflows. It serves as the
    single source of truth for workflow discovery and workflow-specific settings.

    Expected structure:
    {
        "workflows": {
            "consistency_checker": {
                "enabled": bool,
                "description": str,
                "sources": ["docs/**/*.md", "!docs/generated/**/*.md"],  # ← Two-pass glob
                "config": {
                    "glossary_path": "reference/glossary.yaml",
                    "exclude_markers": ["# --no-consistency-check"]     # ← List of markers
                }
            },
            "alt_text_suggestion": { ... },
            "headings_check": { ... }
        },
        "output": {                                                      # ← Optional
            "artifact_name": str,
            "format": str,
            ...
        }
    }

    Args:
        config_path: Path to ai-workflows.yaml (relative or absolute)

    Returns:
        Validated configuration dictionary.

    Raises:
        FileNotFoundError: If config_path does not exist
        ValueError: If YAML is malformed or structure is invalid

    Example:
        >>> config = load_config("ai-workflows.yaml")
        >>> glossary_path = config["workflows"]["consistency_checker"]["config"]["glossary_path"]
    """
    # Validate file existence
    if not os.path.exists(config_path):
        raise FileNotFoundError(
            f"Config file not found: {config_path}\n"
            f"Expected at: {os.path.abspath(config_path)}"
        )

    # Load YAML
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValueError(
            f"Invalid YAML syntax in {config_path}:\n{str(e)}"
        ) from e
    except Exception as e:
        raise ValueError(
            f"Failed to read {config_path}: {str(e)}"
        ) from e

    # Validate structure: workflows key exists
    if not isinstance(config, dict) or "workflows" not in config:
        raise ValueError(
            f"Invalid config structure in {config_path}: "
            "expected top-level 'workflows' key (dict)"
        )

    workflows = config["workflows"]
    if not isinstance(workflows, dict):
        raise ValueError(
            f"Invalid config structure in {config_path}: "
            f"'workflows' must be a dict, got {type(workflows).__name__}"
        )

    # Validate consistency_checker structure
    if "consistency_checker" not in workflows:
        raise ValueError(
            f"Missing required workflow 'consistency_checker' in {config_path}"
        )

    cc_config = workflows["consistency_checker"]
    if not isinstance(cc_config, dict):
        raise ValueError(
            f"Invalid structure: workflows.consistency_checker must be a dict, "
            f"got {type(cc_config).__name__}"
        )

    if "config" not in cc_config:
        raise ValueError(
            f"Missing 'config' key in workflows.consistency_checker in {config_path}"
        )

    cc_inner = cc_config["config"]
    if not isinstance(cc_inner, dict):
        raise ValueError(
            f"Invalid structure: workflows.consistency_checker.config must be a dict, "
            f"got {type(cc_inner).__name__}"
        )

    if "glossary_path" not in cc_inner:
        raise ValueError(
            f"Missing 'glossary_path' in workflows.consistency_checker.config "
            f"in {config_path}"
        )

    glossary_path = cc_inner["glossary_path"]
    if not isinstance(glossary_path, str):
        raise ValueError(
            f"Invalid value: glossary_path must be a string, "
            f"got {type(glossary_path).__name__}"
        )

    if not glossary_path.strip():
        raise ValueError(
            f"Invalid value: glossary_path cannot be empty in {config_path}"
        )

    # Validate workflow-specific fields (optional but good for portfolio)
    for workflow_name, workflow_config in config["workflows"].items():
        if workflow_config.get("enabled", False):
            # Validate sources (must be a list)
            if "sources" in workflow_config:
                if not isinstance(workflow_config["sources"], list):
                    raise ValueError(
                        f"workflows.{workflow_name}.sources must be a list, "
                        f"got {type(workflow_config['sources']).__name__}"
                    )

            # Validate config.exclude_markers (must be a list of strings)
            if "config" in workflow_config:
                if "exclude_markers" in workflow_config["config"]:
                    markers = workflow_config["config"]["exclude_markers"]
                    if not isinstance(markers, list):
                        raise ValueError(
                            f"workflows.{workflow_name}.config.exclude_markers must be a list"
                        )
                    for marker in markers:
                        if not isinstance(marker, str):
                            raise ValueError(
                                f"workflows.{workflow_name}.config.exclude_markers: "
                                f"all markers must be strings, got {type(marker).__name__}"
                            )

    return config


def load_glossary(glossary_path: str) -> Dict[str, str]:
    """
    Load and validate glossary YAML file.

    This function reads the canonical terminology glossary for the consistency
    checker workflow. It enforces strict validation: all keys and values must be
    strings, the glossary must not be empty, and at least 3 terms must be defined.

    Args:
        glossary_path: Path to glossary YAML file (relative or absolute)

    Returns:
        Validated glossary dictionary with structure:
            {
                "term_name": "Term definition",
                ...
            }

    Raises:
        FileNotFoundError: If glossary_path does not exist
        ValueError: If YAML is malformed, content is invalid, or too few terms exist

    Example:
        >>> glossary = load_glossary("reference/glossary.yaml")
        >>> term_def = glossary.get("documentation")
    """
    # Validate file existence
    if not os.path.exists(glossary_path):
        raise FileNotFoundError(
            f"Glossary file not found: {glossary_path}\n"
            f"Expected at: {os.path.abspath(glossary_path)}"
        )

    # Load YAML
    try:
        with open(glossary_path, "r", encoding="utf-8") as f:
            glossary = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValueError(
            f"Invalid YAML syntax in {glossary_path}:\n{str(e)}"
        ) from e
    except Exception as e:
        raise ValueError(
            f"Failed to read {glossary_path}: {str(e)}"
        ) from e

    # Validate structure: glossary must be a dict
    if not isinstance(glossary, dict):
        raise ValueError(
            f"Invalid glossary structure in {glossary_path}: "
            f"expected dict, got {type(glossary).__name__}"
        )

    # Validate: not empty
    if not glossary:
        raise ValueError(
            f"Empty glossary in {glossary_path}: at least 1 term required"
        )

    # Validate: at least 3 terms
    if len(glossary) < 3:
        raise ValueError(
            f"Insufficient glossary terms in {glossary_path}: "
            f"found {len(glossary)}, need ≥3"
        )

    # Validate: all keys and values are strings
    for key, value in glossary.items():
        if not isinstance(key, str):
            raise ValueError(
                f"Invalid key type in {glossary_path}: "
                f"all keys must be strings, got {type(key).__name__}"
            )
        if not isinstance(value, str):
            raise ValueError(
                f"Invalid value type in {glossary_path}: "
                f"term '{key}' value must be string, got {type(value).__name__}"
            )

    return glossary