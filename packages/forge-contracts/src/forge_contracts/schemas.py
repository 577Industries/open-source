"""Shared typed contracts for all three Forge OS v1.0 layers."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

SensitivityTier = Literal["public", "internal", "confidential", "restricted"]
SENSITIVITY_ORDER: dict[SensitivityTier, int] = {
    "public": 0,
    "internal": 1,
    "confidential": 2,
    "restricted": 3,
}

ModelTrack = Literal["tabular_fraud", "open_weight_llm"]
StageName = Literal[
    "data_prep",
    "training",
    "aggregation",
    "evaluation",
    "benchmarking",
    "validation",
    "deployment",
]
STAGE_ORDER: tuple[StageName, ...] = (
    "data_prep",
    "training",
    "aggregation",
    "evaluation",
    "benchmarking",
    "validation",
    "deployment",
)

StageStatus = Literal["pending", "running", "passed", "failed", "blocked"]
RolloutStage = Literal["shadow", "canary", "active", "rolled_back", "retired"]
ComputeBackendType = Literal["local", "aws_vpc", "aws_govcloud", "ssh_docker"]
RoutingMode = Literal["sovereign_only", "hybrid"]
SovereigntyTier = Literal["zero_egress", "redacted_byok", "hybrid_byok"]
DeploymentTopology = Literal["local_airgap", "byoc_vpc", "govcloud_enclave", "managed_single_tenant"]
ProviderKind = Literal[
    "local_forge",
    "local_vllm",
    "local_llamacpp",
    "byok_openai",
    "byok_anthropic",
    "byok_gemini",
    "optional_bedrock",
    "optional_azure_openai",
]
GraduationStatus = Literal[
    "observing",
    "shadow_testing",
    "ready_to_graduate",
    "awaiting_human_signoff",
    "graduated",
    "rolled_back",
]
GuardrailLevel = Literal["none", "log", "pause", "block"]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired", "executed"]
ToolEffect = Literal["read", "action"]
ToolClassifiedBy = Literal["declared", "default"]
UserRole = Literal["viewer", "ml_engineer", "risk_officer", "approver", "admin"]
FeedbackOutcome = Literal[
    "approved_as_is",
    "approved_with_edit",
    "rejected_false_positive",
    "confirmed_fraud",
    "confirmed_legit",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


class RedactionFinding(BaseModel):
    column: str
    rule: str
    count: int
    replacement_token: str


class RedactionReceipt(BaseModel):
    scanned_cells: int = 0
    total_redactions: int = 0
    findings: list[RedactionFinding] = Field(default_factory=list)
    policy_version: str = "1.0.0"
    created_at: datetime = Field(default_factory=utc_now)


class SplitManifest(BaseModel):
    strategy: Literal["stratified", "temporal", "entity_grouped", "temporal_entity"]
    seed: int = 42
    train_count: int
    val_count: int
    test_count: int
    train_sha256: str
    val_sha256: str
    test_sha256: str
    entity_column: str | None = None
    time_column: str | None = None
    leakage_checked: bool = True
    leakage_passed: bool = True
    leakage_details: list[str] = Field(default_factory=list)


class DatasetDatasheet(BaseModel):
    dataset_id: str
    version: str = "1.0.0"
    name: str
    domain: str = "general"
    license: str = "Apache-2.0"
    description: str = ""
    fingerprint_sha256: str
    row_count: int
    column_count: int
    columns: dict[str, str]
    label_column: str | None = None
    label_balance: dict[str, float] = Field(default_factory=dict)
    sensitivity_tier: SensitivityTier = "internal"
    allow_training: bool = True
    allow_eval: bool = True
    allow_agent_rag: bool = True
    pii_redacted: bool = True
    redaction_receipt: RedactionReceipt = Field(default_factory=RedactionReceipt)
    split_manifest: SplitManifest | None = None
    source_uri: str = ""
    storage_path: str = ""
    embedding_model: str = ""
    created_at: datetime = Field(default_factory=utc_now)


class BaseModelPin(BaseModel):
    model_id: str
    family: str
    revision: str = "pinned-local"
    weight_sha256: str
    license: str = "Apache-2.0"
    parameter_count_hint: str = ""
    local_path: str | None = None


class StageArtifact(BaseModel):
    name: str
    kind: str
    path: str
    sha256: str
    size_bytes: int
    metadata: dict[str, Any] = Field(default_factory=dict)


class GateCheck(BaseModel):
    name: str
    passed: bool
    observed: Any = None
    threshold: Any = None
    message: str = ""


class StageResult(BaseModel):
    stage: StageName
    status: StageStatus
    started_at: datetime = Field(default_factory=utc_now)
    completed_at: datetime = Field(default_factory=utc_now)
    duration_seconds: float = 0.0
    input_hash: str
    output_hash: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    artifacts: list[StageArtifact] = Field(default_factory=list)
    gate_checks: list[GateCheck] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    error: str | None = None


class ValidationPolicy(BaseModel):
    min_primary_metric: float = 0.50
    primary_metric_name: str = "pr_auc"
    min_gain_over_baseline: float = 0.0
    max_fpr_at_threshold: float = 0.05
    max_fairness_disparity: float = 0.25
    max_p95_latency_ms: float = 200.0
    max_peak_vram_mb: float = 7800.0
    require_zero_leakage: bool = True
    require_human_approval: bool = True
    opa_policy_path: str | None = None


class PipelineSpec(BaseModel):
    pipeline_id: str
    name: str
    track: ModelTrack
    dataset_id: str
    dataset_fingerprint: str
    base_model: BaseModelPin
    compute_backend: ComputeBackendType = "local"
    seed: int = 42
    stage_configs: dict[str, dict[str, Any]] = Field(default_factory=dict)
    validation_policy: ValidationPolicy = Field(default_factory=ValidationPolicy)
    deployment_config: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class ModelCard(BaseModel):
    model_id: str
    version: str
    run_id: str
    track: ModelTrack
    base_model: BaseModelPin
    dataset_fingerprint: str
    intended_use: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    benchmark_summary: dict[str, Any] = Field(default_factory=dict)
    fairness_summary: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)
    hardware_profile: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class HumanApprovalSignature(BaseModel):
    """Cryptographically verified human sign-off bound to an exact artifact or action digest."""

    approver_id: str
    approver_name: str
    approver_role: UserRole = "approver"
    approver_key_id: str
    approver_public_pem: str
    auth_method: Literal["ed25519_keypair", "webauthn_assertion"] = "ed25519_keypair"
    challenge_nonce: str
    signed_digest_sha256: str
    signature_ed25519: str
    signed_at: datetime = Field(default_factory=utc_now)


class ReleaseManifest(BaseModel):
    manifest_id: str
    run_id: str
    model_id: str
    version: str
    candidate_artifact_sha256: str
    dataset_fingerprint: str
    base_model_sha256: str
    pipeline_spec_sha256: str
    sbom_sha256: str
    validation_passed: bool
    policy_decision_hash: str
    human_approver: str | None = None
    human_approved_at: datetime | None = None
    human_signature: HumanApprovalSignature | None = None
    merkle_leaf_index: int | None = None
    merkle_root: str | None = None
    signature_ed25519: str | None = None
    signer_key_id: str | None = None
    signature_mldsa65: str | None = None
    signer_mldsa65_key_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class ModelPassport(BaseModel):
    """Portable, dual-signed (Ed25519 + NIST FIPS 204 ML-DSA-65) compliance passport."""

    passport_version: str = "1.0.0"
    passport_id: str
    run_id: str
    model_id: str
    version: str
    track: ModelTrack
    candidate_artifact_sha256: str
    dataset_fingerprint: str
    base_model_sha256: str
    pipeline_spec_sha256: str
    sbom_sha256: str
    policy_decision_hash: str
    validation_passed: bool
    merkle_leaf_index: int | None = None
    merkle_root: str | None = None
    human_approver: str | None = None
    human_signature_verified: bool = False
    compliance_frameworks: list[str] = Field(
        default_factory=lambda: ["SR-11-7", "EU-AI-Act", "NIST-AI-RMF", "DoD-RMF-ATO"]
    )
    signer_ed25519_key_id: str
    signer_mldsa65_key_id: str
    signature_ed25519: str
    signature_mldsa65: str
    created_at: datetime = Field(default_factory=utc_now)


class RunRecord(BaseModel):
    run_id: str
    pipeline_spec: PipelineSpec
    pipeline_spec_sha256: str
    git_commit: str = "uncommitted"
    env_lock_sha256: str = ""
    hardware_fingerprint: dict[str, Any] = Field(default_factory=dict)
    status: StageStatus = "pending"
    stages: dict[StageName, StageResult] = Field(default_factory=dict)
    candidate_artifact_sha256: str | None = None
    model_card: ModelCard | None = None
    release_manifest: ReleaseManifest | None = None
    parent_run_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class DeploymentRecord(BaseModel):
    deployment_id: str
    model_id: str
    version: str
    run_id: str
    track: ModelTrack
    artifact_sha256: str
    artifact_path: str
    release_manifest_id: str
    rollout_stage: RolloutStage = "shadow"
    endpoint_url: str
    serving_backend: str
    canary_percent: int = 0
    active: bool = True
    previous_deployment_id: str | None = None
    telemetry: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class AutotuneTrialRecord(BaseModel):
    trial_id: str
    study_id: str
    run_id: str
    track: ModelTrack = "tabular_fraud"
    dataset_fingerprint: str
    dataset_meta_features: dict[str, float] = Field(default_factory=dict)
    config: dict[str, Any]
    primary_metric_name: str
    primary_metric_value: float
    latency_p95_ms: float
    peak_memory_mb: float
    pareto_optimal: bool = False
    pruned: bool = False
    failed: bool = False
    failure_reason: str = ""
    rationale: str = ""
    created_at: datetime = Field(default_factory=utc_now)


class FailureMemoryRecord(BaseModel):
    """Counterfactual failure record preventing autotune from repeating OOM/collapsed configs."""

    failure_id: str
    track: ModelTrack
    dataset_fingerprint: str
    hardware_gpu_name: str
    hardware_vram_mb: float
    config: dict[str, Any]
    failure_category: Literal["oom", "divergence", "latency_sla", "policy_fail", "runtime_error"]
    reason: str
    created_at: datetime = Field(default_factory=utc_now)


class FeedbackEvent(BaseModel):
    """Layer 3 human approval, edit, or outcome event feeding the Closed-Loop Flywheel."""

    feedback_id: str
    source_type: Literal["approval_decision", "human_edit", "case_disposition", "drift_alert"]
    agent_id: str
    task_id: str
    approval_id: str | None = None
    model_id: str
    model_digest: str
    training_run_id: str
    dataset_fingerprint: str
    outcome: FeedbackOutcome
    input_payload: dict[str, Any]
    model_output: dict[str, Any]
    preferred_output: dict[str, Any] | None = None
    rejected_output: dict[str, Any] | None = None
    ground_truth_label: int | None = None
    actor_id: str
    notes: str = ""
    consumed_by_cycle_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class FlywheelCycleRecord(BaseModel):
    """Governed closed-loop self-improvement cycle: Layer 3 feedback -> Layer 1 -> Layer 2 -> Stage 6."""

    cycle_id: str
    track: ModelTrack
    champion_run_id: str | None = None
    champion_model_id: str | None = None
    feedback_event_ids: list[str] = Field(default_factory=list)
    derived_dataset_id: str
    derived_dataset_fingerprint: str
    study_id: str | None = None
    challenger_run_id: str
    champion_metric: float
    challenger_metric: float
    metric_delta: float
    recommended_for_promotion: bool
    status: Literal["awaiting_human_signoff", "promoted", "rejected_no_gain"]
    summary: str
    created_at: datetime = Field(default_factory=utc_now)


class ToolEffectSpec(BaseModel):
    """Single-classifier tool effect declaration (unannotated tools fail closed to action)."""

    tool_name: str
    effect: ToolEffect = "action"
    classified_by: ToolClassifiedBy = "default"
    destructive: bool = False
    idempotent: bool = False
    max_spend_usd: float = 0.0
    required_scope: str = ""


class CapabilityGrant(BaseModel):
    """Host-brokered, single-use, short-TTL capability handle (zero ambient credentials)."""

    grant_id: str
    agent_id: str
    task_id: str
    action_type: str
    scope: str
    approval_id: str | None = None
    payload_sha256: str
    token_sha256: str
    expires_at: datetime
    redeemed: bool = False
    redeemed_at: datetime | None = None
    created_at: datetime = Field(default_factory=utc_now)


class PreregisteredProtocol(BaseModel):
    """Immutable preregistered benchmark protocol hash (adapted from command-gate prereg/)."""

    protocol_id: str
    version: str = "1.0.0"
    name: str
    datasets: list[str]
    split_strategy: str
    metrics: list[str]
    seed: int = 42
    models: list[str]
    protocol_sha256: str
    created_at: datetime = Field(default_factory=utc_now)


class AgentActionTrace(BaseModel):
    action_id: str
    agent_id: str
    task_id: str
    action_type: str
    guardrail_level: GuardrailLevel
    tool_effect: ToolEffect = "action"
    classified_by: ToolClassifiedBy = "declared"
    payload_sha256: str
    approval_id: str | None = None
    approved_by: str | None = None
    capability_grant_id: str | None = None
    model_id: str | None = None
    model_digest: str | None = None
    training_run_id: str | None = None
    dataset_fingerprint: str | None = None
    status: ApprovalStatus = "executed"
    citations: list[str] = Field(default_factory=list)
    prev_hash: str = ""
    entry_hash: str = ""
    signature_ed25519: str = ""
    signature_mldsa65: str = ""
    created_at: datetime = Field(default_factory=utc_now)


class ProviderEndpointSpec(BaseModel):
    """Pluggable inference provider specification (local open weights, BYOK frontier, or optional cloud adapter)."""

    provider_id: str
    provider_kind: ProviderKind
    display_name: str
    model_id: str
    base_url: str = ""
    region: str = ""
    api_key_secret_name: str | None = None
    input_cost_per_1m_usd: float = 0.0
    output_cost_per_1m_usd: float = 0.0
    supports_zero_egress: bool = False
    enabled: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkflowSovereigntyPolicy(BaseModel):
    """Per-workflow 3-tier sovereignty, egress allowlist, spend cap, and graduation threshold policy."""

    workflow_id: str
    sovereignty_tier: SovereigntyTier = "zero_egress"
    deployment_topology: DeploymentTopology = "local_airgap"
    primary_provider_id: str = "local-forge"
    fallback_provider_id: str | None = None
    shadow_local_provider_id: str | None = None
    allowed_provider_ids: list[str] = Field(default_factory=list)
    allowed_egress_hosts: list[str] = Field(default_factory=list)
    max_monthly_spend_usd: float = 0.0
    spend_cap_stepdown_provider_id: str | None = None
    require_pii_redaction: bool = True
    reversible_tokenization: bool = True
    custom_redaction_terms: list[str] = Field(default_factory=list)
    min_graduation_parity: float = 0.95
    min_graduation_samples: int = 20
    require_human_graduation_signoff: bool = True


class PromptRedactionAudit(BaseModel):
    """Cryptographically hashable receipt proving PII/secrets were scrubbed before any BYOK egress."""

    audit_id: str
    workflow_id: str
    conversation_id: str | None = None
    sovereignty_tier: SovereigntyTier
    provider_id: str
    prompt_sha256_before: str
    prompt_sha256_after: str
    redacted_entities: dict[str, int] = Field(default_factory=dict)
    total_redactions: int = 0
    reversible_tokens_issued: int = 0
    redaction_scope: str = "regex_luhn_and_custom_denylist"
    scope_limitations: list[str] = Field(
        default_factory=lambda: [
            (
                "Regex, Luhn, and explicit custom denylist terms only; free-text names, street addresses, "
                "and unstructured confidential prose are not guaranteed to be detected. Use zero_egress "
                "for strict zero-leakage workloads."
            )
        ]
    )
    egress_allowed: bool = False
    blocked_reason: str | None = None
    created_at: datetime = Field(default_factory=utc_now)


class ShadowEvalSample(BaseModel):
    """Single paired teacher-vs-student shadow evaluation observation with deterministic verifier verdict."""

    sample_id: str
    workflow_id: str
    teacher_provider_id: str
    teacher_model_id: str
    student_model_id: str
    prompt_sha256: str
    teacher_latency_ms: float
    student_latency_ms: float
    teacher_cost_usd: float = 0.0
    student_cost_usd: float = 0.0
    verifier_name: str = "strict_json_schema"
    teacher_verifier_passed: bool = True
    student_verifier_passed: bool = True
    parity_score: float = 1.0
    created_at: datetime = Field(default_factory=utc_now)


class WorkflowGraduationReport(BaseModel):
    """Live graduation readiness scorecard comparing BYOK frontier spend vs. client-owned local model."""

    workflow_id: str
    status: GraduationStatus = "observing"
    sovereignty_tier: SovereigntyTier = "zero_egress"
    deployment_topology: DeploymentTopology = "local_airgap"
    teacher_provider_id: str = ""
    student_model_id: str = ""
    sample_count: int = 0
    mean_parity_score: float = 0.0
    student_verifier_pass_rate: float = 0.0
    teacher_verifier_pass_rate: float = 0.0
    estimated_monthly_teacher_cost_usd: float = 0.0
    estimated_monthly_student_cost_usd: float = 0.0
    estimated_monthly_savings_usd: float = 0.0
    estimated_savings_pct: float = 0.0
    ready_for_graduation: bool = False
    graduation_passport_id: str | None = None
    updated_at: datetime = Field(default_factory=utc_now)


class GraduationPassport(BaseModel):
    """Portable, dual-signed proof that a workflow graduated from BYOK/frontier teacher to an owned local model."""

    passport_version: str = "2.0.0"
    passport_kind: Literal["forge_os_graduation"] = "forge_os_graduation"
    passport_id: str
    workflow_id: str
    deployment_topology: DeploymentTopology
    previous_sovereignty_tier: SovereigntyTier
    graduated_sovereignty_tier: SovereigntyTier = "zero_egress"
    teacher_provider_id: str
    teacher_model_id: str
    student_model_id: str
    student_artifact_sha256: str
    artifact_filename: str | None = None
    artifact_sha256: str | None = None
    sample_count: int
    mean_parity_score: float
    student_verifier_pass_rate: float
    min_graduation_parity: float | None = None
    min_student_verifier_pass_rate: float | None = None
    estimated_savings_pct: float
    merkle_leaf_index: int | None = None
    merkle_root: str | None = None
    human_approver: str | None = None
    human_signature_verified: bool = False
    signer_ed25519_key_id: str
    signer_mldsa65_key_id: str
    signature_ed25519: str
    signature_mldsa65: str
    created_at: datetime = Field(default_factory=utc_now)


CostEventKind = Literal[
    "success_tokens",
    "failed_retry_escalation",
    "shadow_eval",
    "infra_active",
    "infra_idle_allocated",
    "human_review",
    "amortized_train",
]


class CostEvent(BaseModel):
    """Append-only hash-chained event capturing true all-in Cost per Accepted Result (CPAR)."""

    event_id: str
    workflow_id: str
    task_id: str = ""
    event_kind: CostEventKind
    provider_id: str = ""
    model_id: str = ""
    cost_usd: float = 0.0
    accepted_results: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    human_review_minutes: float = 0.0
    utilization_pct: float | None = None
    notes: str = ""
    prev_hash: str = ""
    entry_hash: str = ""
    created_at: datetime = Field(default_factory=utc_now)


class CPARSummary(BaseModel):
    """Auditable all-in Cost per Accepted Result breakdown and utilization breakeven summary."""

    workflow_id: str
    accepted_results: int = 0
    success_tokens_usd: float = 0.0
    failed_retry_escalation_usd: float = 0.0
    shadow_eval_usd: float = 0.0
    infra_active_usd: float = 0.0
    infra_idle_allocated_usd: float = 0.0
    human_review_usd: float = 0.0
    amortized_train_usd: float = 0.0
    total_cost_usd: float = 0.0
    cpar_usd: float | None = None
    ledger_verified: bool = True
    utilization_scenarios: dict[str, dict[str, float | None]] = Field(default_factory=dict)


class GraduationRollbackReceipt(BaseModel):
    """Dual-signed proof that a graduated workflow deterministically rolled back to its prior policy."""

    receipt_version: str = "2.0.0"
    receipt_id: str
    workflow_id: str
    graduation_passport_id: str | None = None
    reason: str
    triggered_by: str
    previous_sovereignty_tier: SovereigntyTier
    restored_sovereignty_tier: SovereigntyTier
    previous_primary_provider_id: str
    restored_primary_provider_id: str
    previous_policy_sha256: str
    restored_policy_sha256: str
    signer_ed25519_key_id: str
    signer_mldsa65_key_id: str
    signature_ed25519: str
    signature_mldsa65: str
    created_at: datetime = Field(default_factory=utc_now)


EXPORTABLE_MODELS: tuple[type[BaseModel], ...] = (
    DatasetDatasheet,
    PipelineSpec,
    StageResult,
    ModelCard,
    HumanApprovalSignature,
    ReleaseManifest,
    ModelPassport,
    RunRecord,
    DeploymentRecord,
    AutotuneTrialRecord,
    FailureMemoryRecord,
    FeedbackEvent,
    FlywheelCycleRecord,
    ToolEffectSpec,
    CapabilityGrant,
    PreregisteredProtocol,
    AgentActionTrace,
    ProviderEndpointSpec,
    WorkflowSovereigntyPolicy,
    PromptRedactionAudit,
    ShadowEvalSample,
    WorkflowGraduationReport,
    GraduationPassport,
    CostEvent,
    CPARSummary,
    GraduationRollbackReceipt,
)


def export_json_schemas(output_dir: Path) -> list[Path]:
    """Write deterministic JSON Schema files for all core Forge OS v1.0 contracts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for model_cls in EXPORTABLE_MODELS:
        out_path = output_dir / f"{model_cls.__name__}.schema.json"
        schema = model_cls.model_json_schema()
        out_path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(out_path)
    return written
