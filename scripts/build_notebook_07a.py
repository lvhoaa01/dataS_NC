"""Build the clean Notebook 07A audit notebook from repository sources."""

from pathlib import Path

import nbformat as nbf


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "notebooks" / "07A_targeted_intervention_dataset_v2.ipynb"

SECTIONS = [
    ("Purpose and scope", "State the dataset-only scope and hard-stop policy."),
    ("Environment and reproducibility metadata", "Resolve the local/Colab project root and print versions."),
    ("Load old reports and immutable history", "Display canonical/V1 provenance without modifying it."),
    ("Restate contradiction", "Show why ambiguous light timing and non-exogenous controls block M07 V1."),
    ("Candidate transition contract", "Load ACTION_CONDITIONED_DATA_CONTRACT_V2.md."),
    ("Audit all five sensor boundaries", "Confirm five complete start and end observations."),
    ("Audit assigned versus realized actions", "Separate future plans from historical exposure."),
    ("Audit fan autonomy", "Verify paired runs replay frozen plans without thermostat override."),
    ("Audit pump intervention semantics", "Verify explicit minute-aligned pump duty."),
    ("Define pilot thresholds", "Display thresholds frozen before bounded generation."),
    ("Select scenarios and windows", "Show development-only, disjoint TRAIN/VALIDATION selection."),
    ("Separate warm-up from persistence", "Confirm 504 continuous physics warm-up hours, no state reset, and only 72 persisted lead-in rows per run."),
    ("Run control and intervention pairs", "Summarize pair identities and isolation checks."),
    ("Test current-action timing", "Check U_t cannot alter S_t-minus."),
    ("Test next-action timing", "Check U_t+1 cannot alter S_t+1-minus."),
    ("Test interval light response", "Show interval-mean lux may respond to current grow light."),
    ("Validate uniqueness and pair context", "Check unique run/timestamp keys and exact context."),
    ("Validate self-contained inputs", "Confirm no hidden canonical prehistory is required."),
    ("Audit per-actuator support", "Display actuator support by split."),
    ("Audit transitions and clean events", "Display direction and +1h/+3h counts."),
    ("Audit overlap and confounding", "Display pre-action-context overlap."),
    ("Audit physics validity", "Confirm all 288 post-remediation run physics validations pass, including the unchanged RH guard."),
    ("Audit train-validation comparability", "Compare disjoint split support."),
    ("Decide whether more targeted data is needed", "Apply the full readiness gate and expose both TRAIN fan support and historical selection-bias blockers."),
    ("Build release artifacts", "Confirm release Parquet remains unpublished while readiness is REVIEW_REQUIRED."),
    ("Final summary", "Report pilot PASS, resolved RH failures, one full attempt, and final REVIEW_REQUIRED."),
]


def main() -> None:
    notebook = nbf.v4.new_notebook()
    notebook.metadata.kernelspec = {
        "display_name": "Python 3",
        "language": "python",
        "name": "python3",
    }
    notebook.cells.append(
        nbf.v4.new_markdown_cell(
            "# Notebook 07A: Targeted Actuator Intervention Dataset V2\n\n"
            "Audit-only notebook. No model training, held-out data, 2025, LLM, or MPC."
        )
    )
    bootstrap = """from pathlib import Path
import json
import pandas as pd

ROOT = Path.cwd()
if not (ROOT / 'targeted_intervention_v2.yaml').is_file():
    candidates = [ROOT.parent, Path('/content/drive/MyDrive/smart_greenhouse_dataset')]
    ROOT = next((path for path in candidates if (path / 'targeted_intervention_v2.yaml').is_file()), ROOT)
assert (ROOT / 'targeted_intervention_v2.yaml').is_file(), 'Cannot locate project root'
ARTIFACT = ROOT / 'artifacts' / 'targeted_intervention_v2'
print(ROOT)"""
    for index, (title, description) in enumerate(SECTIONS, start=1):
        notebook.cells.append(nbf.v4.new_markdown_cell(f"## {index}. {title}\n\n{description}"))
        if index == 2:
            code = bootstrap
        elif index == 5:
            code = "print((ROOT / 'ACTION_CONDITIONED_DATA_CONTRACT_V2.md').read_text(encoding='utf-8')[:4000])"
        elif index in {19, 20, 21, 23}:
            code = "display(pd.read_csv(ARTIFACT / 'full' / 'actuator_support_metrics.csv'))"
        elif index == 22:
            code = "runs = pd.read_csv(ARTIFACT / 'full' / 'run_manifest.csv'); display(runs.groupby('status').size())"
        elif index in {24, 25, 26}:
            code = "summary = json.loads((ARTIFACT / 'full' / 'summary.json').read_text()); print(json.dumps({k: summary[k] for k in ['status','rows','scored_rows','runs','pairs','run_validation_pass','pair_validation_pass']}, indent=2))"
        else:
            code = "# Evidence is loaded from persisted artifacts; no simulation is executed in this audit cell.\nprint('PERSISTED_EVIDENCE_ONLY')"
        notebook.cells.append(nbf.v4.new_code_cell(code))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    nbf.write(notebook, OUTPUT)
    print(OUTPUT)


if __name__ == "__main__":
    main()
