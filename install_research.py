"""Reviewable integration installer. Dry-run by default; no git commits or pushes."""
import argparse
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODULE = Path('backend/app/ai/agents/research')
CONTROLLER = Path('backend/app/controllers/chat_controller.py')
SUPERVISOR = Path('backend/app/ai/orchestration/supervisor.py')

DIRECT_MARKER = '        # 5. Nora (Marketing) & Tarek (Research)'
STREAM_MARKER = '        # 5. Nora & Tarek'
DELEGATE_MARKER = '        # Nora (Marketing) & Tarek (Research)'
DIRECT = '''        # Tarek — dedicated evidence-first research workflow
        if hired_agent.category == AgentCategory.MARKET_CUSTOMER_RESEARCHER:
            from app.ai.agents.research.agent import run_research_agent
            return await run_research_agent(
                user_message=user_text, workspace_id=str(ws.id),
                business_context="\\n".join(p for p in (brand_summary, memories_summary) if p),
                custom_instructions=hired_agent.custom_instructions,
                conversation_history=lc_history,
                catalog_id=str(hired_agent.catalog_id), callbacks=callbacks,
            )
'''
STREAM = '''        # Tarek — stage events and evidence-checked final report
        if hired_agent.category == AgentCategory.MARKET_CUSTOMER_RESEARCHER:
            from app.ai.agents.research.agent import stream_research_agent
            async for ev in stream_research_agent(
                user_message=user_text, workspace_id=str(ws.id),
                business_context="\\n".join(p for p in (brand_summary, memories_summary) if p),
                custom_instructions=hired_agent.custom_instructions,
                conversation_history=lc_history,
                catalog_id=str(hired_agent.catalog_id), callbacks=callbacks,
            ):
                yield (ev["event"], ev["data"])
            return
'''
DELEGATE = '''        if matched_key == "research":
            from app.ai.agents.research.agent import run_research_agent
            from app.ai.tools.rag_tool import active_agent_catalog_id_ctx
            # Do not inherit Alex's global catalog scope. Workspace evidence only
            # until Tarek's authorized catalog ID is available in this context.
            research_token = active_agent_catalog_id_ctx.set(None)
            try:
                research_res = await run_research_agent(
                    user_message=task_description, workspace_id=workspace_id,
                    business_context="\\n".join(p for p in (brand_summary, memories_summary) if p),
                )
            finally:
                active_agent_catalog_id_ctx.reset(research_token)
            return {
                "status": "delegated_success", "specialist_name": spec["name"],
                "specialist_role": spec["role"], "category": spec["category"],
                "reply": research_res["reply"], "deliverable": research_res["deliverable"],
            }
'''


def insert_before(text, marker, block):
    if block in text:
        return text
    if text.count(marker) != 1:
        raise ValueError(f'Expected exactly one anchor: {marker}. Review the current branch manually.')
    return text.replace(marker, block + marker, 1)


def prepare(repo):
    changes = {}
    for file in sorted((ROOT / MODULE).glob('*.py')):
        destination = repo / MODULE / file.name
        text = file.read_text(encoding='utf-8')
        if destination.exists():
            current = destination.read_text(encoding='utf-8')
            if current == text:
                continue
            if file.name == '__init__.py':
                continue  # preserve package initialization in existing repository
            if '# TODO:' not in current or any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) for n in ast.parse(current).body):
                raise ValueError(f'Non-placeholder file exists: {destination}. Merge manually; no changes written.')
        changes[destination] = text
    controller = repo / CONTROLLER
    supervisor = repo / SUPERVISOR
    c = controller.read_text(encoding='utf-8')
    s = supervisor.read_text(encoding='utf-8')
    updated_c = insert_before(insert_before(c, DIRECT_MARKER, DIRECT), STREAM_MARKER, STREAM)
    updated_s = insert_before(s, DELEGATE_MARKER, DELEGATE)
    if c != updated_c:
        changes[controller] = updated_c
    if s != updated_s:
        changes[supervisor] = updated_s
    for path, text in changes.items():
        ast.parse(text, filename=str(path))
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', type=Path, help='Path to local DEPI_Graduation_Project checkout')
    parser.add_argument('--apply', action='store_true', help='Write changes after all anchors and syntax validate')
    args = parser.parse_args()
    repo = args.repo.resolve()
    changes = prepare(repo)
    print(f'{"APPLY" if args.apply else "DRY RUN"}: {len(changes)} files')
    for path, text in changes.items():
        print(path.relative_to(repo))
        if args.apply:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
    print('Review git diff; run offline tests and live integration checks before merging.')

if __name__ == '__main__':
    main()
