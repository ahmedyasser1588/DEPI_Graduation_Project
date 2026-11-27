"""
Orchestration Package
---------------------
Coordinates agent execution workflows:
- routing.py: Resolves the target agent node based on the active conversation's hired_agent_id.
- graph.py: Compiles execution graphs for specialized agents with memory and RAG tools.
- state.py: Defines the shared AgentState across agent nodes.
- supervisor.py: Alex (AI Cofounder) dedicated node for general strategy and team synthesis.
"""
