"""
Web integration package for NavAgent.

Provides the web application layer for the existing
LLM-assisted, constraint-aware 3D navigation system.

Responsibilities:
    - Web API integration.
    - Navigation request processing.
    - Session and execution management.
    - Communication between the frontend and
      the existing navigation engine.

The core navigation algorithms, agent orchestration,
geometry validation, and result schema remain independent
of the web application layer.
"""

__version__ = "1.0.0"