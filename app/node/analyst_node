from typing import Any
from app.agents.analyst import LLMJson, analyze
from app.schemas.state import CaseState

def make_analyst_node(llm_json: LLMJson):
    def analyst_node(state: CaseState) -> dict[str, Any]:
        diagnosis = {"user_message": state.get("user_message"), "conflict_type": state.get("conflict_type"), "known_facts": state.get("facts"), "missing_facts": state.get("missing_facts"), "conflict_candidates": state.get("conflict_candidates"), "questions": state.get("questions"), "warnings": state.get("warnings")}
        output = analyze(diagnosis=diagnosis, llm_json=llm_json, raw_docs=state.get("retrieved_documents"))
        new_output: dict[str, Any] = {"legal_analysis": output.model_dump(), "needs_clarification": output.analysis_status == "needs_clarification", "recommendations": output.recommended_next_steps}

        if output.analysis_status == "analysis_failed":
            raw_errors = state.get("errors")
            if raw_errors is not None:
                existing_errors = list(raw_errors)
            else:
                existing_errors = []

            if output.failure_reason is not None:
                reason = output.failure_reason
            else:
                reason = "unknown_analyst_error"

            existing_errors.append(f"analyst: {reason}")
            new_output["errors"] = existing_errors

        return new_output
    
    return analyst_node
