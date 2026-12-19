# Runtime contract agent adapter `s04-runtime/v1`

The official Harbor contract was not published with this task's local materials. Therefore the core does not guess it. During an actual platform run, after reading the complete real case, task, all inputs and exact `output_contract`, the runtime agent may create a hash-free sibling `<design.json>.runtime.json` with the following explicit adapter. This is *additional* to `<design.json>.adapter.json` when the source design is not already `s04/v1`.

```json
{
  "interface": "s04-runtime/v1",
  "case": "case.json",
  "task": "task.md",
  "inputs": ["case.json", "task.md", "raw.csv", "design.json", "other-input.txt"],
  "resources": ["reference.txt"],
  "case_id_pointer": "/actual_case_id_field",
  "output_contract_pointer": "/actual_contract_field",
  "result_schema": {"type":"object", "required":["case_id", "status"]},
  "schema_explanation": "Explain each field/enum/type from the complete actual contract.",
  "status_map": {"completed":"actual value", "partial":"actual value", "blocked":"actual value", "failed":"actual value"},
  "result_template": {
    "case_id": {"$report":"/case_id"},
    "status": {"$report":"/runtime_status"},
    "output_contract": {"$report":"/output_contract"}
  }
}
```

All paths are relative to the adapter's directory or absolute. Runtime inventory must include case, task, raw CSV, source design and every file under the case directory (each assigned to inputs or resources). Case id and output contract are selected from the actual case with JSON Pointers. Schema validation uses already installed jsonschema and local `$ref` only; no dependency installation or network resolution. The template is the explicit projection into the actual result contract; `{"$report":"/pointer"}` inserts a value from actual run evidence. The resulting official-shaped `result.json` is schema-validated. The complete local run evidence remains in `run_report.json`. If the actual result contract cannot be represented/validated, return a failure in run_report and do not emit a guessed official result.json. At runtime the agent must still confirm that produced files fulfill exact output_contract entries.
