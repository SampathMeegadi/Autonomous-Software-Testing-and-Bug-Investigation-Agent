import React, { useState, useEffect, useCallback } from "react";
import {
  Settings as SettingsIcon,
  Database,
  RefreshCw,
  FileText,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Search,
  Layers,
  Sparkles,
  Copy,
  Check,
  X,
  Filter,
  Globe,
  Plus,
  Trash2,
  ShieldCheck,
  KeyRound,
} from "lucide-react";
import {
  api,
  getStoredApiKey,
  setStoredApiKey,
  type RAGStatusResponse,
  type RAGDocumentStatus,
  type RAGChunk,
  type AllowedEnvironmentItem,
} from "../api/client";
import { LoadingState } from "../components/LoadingState";

export default function Settings() {
  const [ragStatus, setRagStatus] = useState<RAGStatusResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [ingesting, setIngesting] = useState<boolean>(false);
  const [querying, setQuerying] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  // Staleness simulation state for interactive demo (PRD FR20)

  // Search sandbox state
  const [searchQuery, setSearchQuery] = useState<string>("login form session timeout");
  const [searchResults, setSearchResults] = useState<RAGChunk[]>([]);
  const [hasSearched, setHasSearched] = useState<boolean>(false);
  const [copiedChunkIdx, setCopiedChunkIdx] = useState<number | null>(null);

  // Document catalog filtering
  const [docFilter, setDocFilter] = useState<string>("");
  const [selectedCategory, setSelectedCategory] = useState<string>("all");

  // Document modal preview
  const [selectedDoc, setSelectedDoc] = useState<RAGDocumentStatus | null>(null);
  const [previewChunks, setPreviewChunks] = useState<RAGChunk[]>([]);
  const [loadingDocChunks, setLoadingDocChunks] = useState<boolean>(false);
  const [copiedModalChunkIdx, setCopiedModalChunkIdx] = useState<number | null>(null);

  // Target Environments (FR8 Hybrid Allow-List)
  const [environments, setEnvironments] = useState<AllowedEnvironmentItem[]>([]);
  const [blockedDomains, setBlockedDomains] = useState<string[]>([]);
  const [newEnvUrl, setNewEnvUrl] = useState<string>("");
  const [newEnvLabel, setNewEnvLabel] = useState<string>("");
  const [adminKey, setAdminKey] = useState<string>("");
  const [addingEnv, setAddingEnv] = useState<boolean>(false);

  // Runtime API Key for remote deployments (stored in sessionStorage only)
  const [apiKeyInput, setApiKeyInput] = useState<string>(() => getStoredApiKey());
  const [hasStoredApiKey, setHasStoredApiKey] = useState<boolean>(() => Boolean(getStoredApiKey()));

  const fetchStatus = useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const [status, envData] = await Promise.all([
        api.getRagStatus(),
        api.getEnvironments(),
      ]);
      setRagStatus(status);
      setEnvironments(envData.environments);
      setBlockedDomains(envData.blocked_production_domains || []);
    } catch (err: any) {
      setError(err?.message || "Failed to load RAG knowledge base status");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    Promise.all([api.getRagStatus(), api.getEnvironments()])
      .then(([status, envData]) => {
        if (!cancelled) {
          setRagStatus(status);
          setEnvironments(envData.environments);
          setBlockedDomains(envData.blocked_production_domains || []);
          setError(null);
        }
      })
      .catch((err: any) => {
        if (!cancelled) {
          setError(err?.message || "Failed to load RAG knowledge base status");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleAddEnvironment = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newEnvUrl.trim()) return;
    try {
      setAddingEnv(true);
      setError(null);
      setSuccessMessage(null);
      const added = await api.addEnvironment(
        adminKey,
        newEnvUrl.trim(),
        newEnvLabel.trim() || undefined
      );
      setNewEnvUrl("");
      setNewEnvLabel("");
      setSuccessMessage(`Authorized ${added.origin} for staging test execution.`);
      const envData = await api.getEnvironments();
      setEnvironments(envData.environments);
    } catch (err: any) {
      setError(err?.message || "Failed to authorize target environment");
    } finally {
      setAddingEnv(false);
    }
  };

  const handleDeleteEnvironment = async (id: string, origin: string) => {
    try {
      setError(null);
      await api.deleteEnvironment(adminKey, id);
      setEnvironments((prev) => prev.filter((item) => item.id !== id));
      setSuccessMessage(`Removed ${origin} from authorized environments.`);
    } catch (err: any) {
      setError(err?.message || "Failed to remove environment");
    }
  };

  const handleSaveApiKey = (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = apiKeyInput.trim();
    setStoredApiKey(trimmed);
    setHasStoredApiKey(Boolean(trimmed));
    setError(null);
    setSuccessMessage(
      trimmed
        ? "API key saved to browser sessionStorage for protected endpoints."
        : "API key cleared from browser sessionStorage."
    );
  };

  const handleClearApiKey = () => {
    setStoredApiKey("");
    setApiKeyInput("");
    setHasStoredApiKey(false);
    setSuccessMessage("API key cleared from browser sessionStorage.");
  };

  const handleIngest = async () => {
    try {
      setIngesting(true);
      setError(null);
      setSuccessMessage(null);
      const res = await api.ragIngest();
      setSuccessMessage(
        `Successfully re-indexed ${res.files_processed} files (${res.total_chunks} chunks). ChromaDB collection size: ${res.collection_size}`
      );
      await fetchStatus();
    } catch (err: any) {
      setError(err?.message || "Ingestion failed");
    } finally {
      setIngesting(false);
    }
  };

  const handleSearch = async (e?: React.FormEvent, customQuery?: string) => {
    if (e) e.preventDefault();
    const queryToRun = customQuery !== undefined ? customQuery : searchQuery;
    if (!queryToRun.trim()) return;
    try {
      setQuerying(true);
      setError(null);
      const res = await api.ragQuery(queryToRun, 4);
      setSearchResults(res.chunks);
      setHasSearched(true);
    } catch (err: any) {
      setError(err?.message || "Query failed");
    } finally {
      setQuerying(false);
    }
  };

  const openDocPreview = async (doc: RAGDocumentStatus) => {
    setSelectedDoc(doc);
    try {
      setLoadingDocChunks(true);
      const res = await api.ragQuery(doc.filename.replace(/\.md$/, ""), 6);
      const filtered = res.chunks.filter(
        (c) => c.source.toLowerCase() === doc.source.toLowerCase()
      );
      setPreviewChunks(filtered.length > 0 ? filtered : res.chunks);
    } catch {
      setPreviewChunks([]);
    } finally {
      setLoadingDocChunks(false);
    }
  };

  const copyToClipboard = (text: string, isModal: boolean, idx: number) => {
    navigator.clipboard.writeText(text);
    if (isModal) {
      setCopiedModalChunkIdx(idx);
      setTimeout(() => setCopiedModalChunkIdx(null), 1800);
    } else {
      setCopiedChunkIdx(idx);
      setTimeout(() => setCopiedChunkIdx(null), 1800);
    }
  };

  // Format date helper
  const formatDate = (isoString?: string | null) => {
    if (!isoString) return "Not recorded";
    try {
      const d = new Date(isoString);
      return (
        d.toLocaleDateString("en-US", {
          month: "short",
          day: "numeric",
          year: "numeric",
        }) +
        " " +
        d.toLocaleTimeString("en-US", {
          hour: "2-digit",
          minute: "2-digit",
        })
      );
    } catch {
      return isoString;
    }
  };

  // Doc type styling helper
  const getDocTypeBadge = (type: string) => {
    switch (type) {
      case "past_bug":
        return {
          label: "Past Bug",
          badge: "bg-rose-500/10 text-rose-700 dark:text-rose-400 border-rose-500/20",
        };
      case "app_flow":
        return {
          label: "App Flow",
          badge: "bg-indigo-500/10 text-indigo-700 dark:text-indigo-400 border-indigo-500/20",
        };
      case "coding_standards":
        return {
          label: "Standards",
          badge: "bg-cyan-500/10 text-cyan-700 dark:text-cyan-400 border-cyan-500/20",
        };
      default:
        return {
          label: "General",
          badge: "bg-surface-secondary text-text-secondary border-border",
        };
    }
  };

  // Staleness is computed server-side (build version + source-file content hash, FR20)
  const currentTargetVersion = ragStatus?.build_version || "";
  const processedDocs = ragStatus?.documents || [];

  const filteredDocs = processedDocs.filter((doc) => {
    const matchesFilter =
      doc.filename.toLowerCase().includes(docFilter.toLowerCase()) ||
      doc.doc_type.toLowerCase().includes(docFilter.toLowerCase()) ||
      doc.build_version.toLowerCase().includes(docFilter.toLowerCase());
    const matchesCategory =
      selectedCategory === "all" || doc.doc_type === selectedCategory;
    return matchesFilter && matchesCategory;
  });

  const staleCount = processedDocs.filter((d) => d.is_stale).length;
  const freshCount = processedDocs.length - staleCount;
  const freshnessPercent =
    processedDocs.length > 0
      ? Math.round((freshCount / processedDocs.length) * 100)
      : 100;

  const quickSearchPrompts = [
    "login form session timeout",
    "stale locator fallback behavior",
    "checkout button race condition",
    "token expiration 401 handler",
  ];

  if (loading && !ragStatus) {
    return <LoadingState message="Loading Knowledge Infrastructure & Vector Store..." />;
  }

  return (
    <div className="space-y-6 max-w-7xl mx-auto pb-16">
      {/* ── Page Header ─────────────────────────────────────── */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-5">
        <div className="flex items-center gap-3">
          <div className="flex items-center justify-center w-10 h-10 rounded-lg bg-surface-secondary border border-border text-text-primary">
            <SettingsIcon className="w-5 h-5 text-accent" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold text-text-primary tracking-tight">
                Knowledge Infrastructure & Settings
              </h1>
              <span className="px-2 py-0.5 rounded text-[10px] font-mono font-medium border border-border bg-surface-secondary text-text-muted">
                ChromaDB v0.4 · HNSW Cosine
              </span>
            </div>
            <p className="text-xs text-text-muted mt-0.5">
              Vector embeddings, document staleness tracking (PRD FR19/FR20), and retrieval grounding
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2.5">
          <button
            id="reingest-corpus-btn"
            onClick={handleIngest}
            disabled={ingesting || loading}
            className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium transition-all cursor-pointer shadow-sm ${
              ingesting
                ? "bg-surface-secondary border border-border text-text-muted cursor-not-allowed"
                : "bg-accent hover:bg-accent-hover text-white active:scale-[0.99]"
            }`}
          >
            <RefreshCw className={`w-3.5 h-3.5 ${ingesting ? "animate-spin" : ""}`} />
            <span>{ingesting ? "Re-Indexing Vectors..." : "Re-Index Corpus"}</span>
          </button>
        </div>
      </div>

      {/* Notifications */}
      {error && (
        <div className="p-3.5 rounded-lg border border-error/30 bg-error/10 text-error text-xs flex items-center justify-between gap-3 animate-in fade-in duration-200">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span className="font-medium">{error}</span>
          </div>
          <button
            onClick={() => setError(null)}
            className="text-error hover:opacity-80 p-1"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {successMessage && (
        <div className="p-3.5 rounded-lg border border-success/30 bg-success/10 text-success text-xs flex items-center justify-between gap-3 animate-in fade-in duration-200">
          <div className="flex items-center gap-2.5">
            <CheckCircle2 className="w-4 h-4 shrink-0" />
            <span className="font-medium">{successMessage}</span>
          </div>
          <button
            onClick={() => setSuccessMessage(null)}
            className="text-success hover:opacity-80 p-1"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* ── Status Metrics Cards (4 Dense Telemetry Tiles) ───────── */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total Chunks */}
        <div className="rounded-xl border border-border bg-surface-elevated p-4 flex flex-col justify-between hover:border-border-active transition-colors">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-text-muted">Collection Vectors</span>
            <div className="w-8 h-8 rounded-lg bg-surface-secondary border border-border flex items-center justify-center text-accent">
              <Database className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <div className="flex items-baseline gap-2">
              <span className="text-2xl font-bold font-mono text-text-primary tracking-tight">
                {ragStatus?.collection_size ?? 0}
              </span>
              <span className="text-xs text-text-muted">active chunks</span>
            </div>
            <div className="mt-2 text-[11px] text-text-secondary flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
              <span>ChromaDB Embedded Storage</span>
            </div>
          </div>
        </div>

        {/* Indexed Files */}
        <div className="rounded-xl border border-border bg-surface-elevated p-4 flex flex-col justify-between hover:border-border-active transition-colors">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-text-muted">Indexed Documents</span>
            <div className="w-8 h-8 rounded-lg bg-surface-secondary border border-border flex items-center justify-center text-cyan-600 dark:text-cyan-400">
              <FileText className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <div className="flex items-baseline gap-2">
              <span className="text-2xl font-bold font-mono text-text-primary tracking-tight">
                {ragStatus?.corpus_files?.length ?? 0}
              </span>
              <span className="text-xs text-text-muted">corpus markdown files</span>
            </div>
            <div className="mt-2 text-[11px] text-text-secondary truncate font-mono">
              dir: {ragStatus?.corpus_dir ? ragStatus.corpus_dir.split(/[/\\]/).pop() : "corpus"}
            </div>
          </div>
        </div>

        {/* Target Build Version (FR20) */}
        <div className="rounded-xl border border-border bg-surface-elevated p-4 flex flex-col justify-between hover:border-border-active transition-colors">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-text-muted">Target Build (FR20)</span>
            <div className="w-8 h-8 rounded-lg bg-surface-secondary border border-border flex items-center justify-center text-indigo-600 dark:text-indigo-400">
              <Layers className="w-4 h-4" />
            </div>
          </div>
          <div className="mt-3">
            <div className="flex items-baseline gap-2">
              <span className="text-2xl font-bold font-mono text-text-primary tracking-tight">
                v{currentTargetVersion}
              </span>
              <span className="text-[10px] px-2 py-0.5 rounded font-mono font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/20">
                BUILD_VERSION
              </span>
            </div>
            <div className="mt-2 text-[11px] text-text-secondary">
              Baseline freshness reference marker
            </div>
          </div>
        </div>

        {/* Freshness Health */}
        <div className="rounded-xl border border-border bg-surface-elevated p-4 flex flex-col justify-between hover:border-border-active transition-colors">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-text-muted">Freshness Index</span>
            <div
              className={`w-8 h-8 rounded-lg flex items-center justify-center ${
                staleCount === 0
                  ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                  : "bg-amber-500/10 text-amber-600 dark:text-amber-400"
              }`}
            >
              {staleCount === 0 ? (
                <CheckCircle2 className="w-4 h-4" />
              ) : (
                <AlertTriangle className="w-4 h-4" />
              )}
            </div>
          </div>
          <div className="mt-3">
            <div className="flex items-baseline gap-2">
              <span
                className={`text-2xl font-bold font-mono tracking-tight ${
                  staleCount === 0 ? "text-emerald-600 dark:text-emerald-400" : "text-amber-600 dark:text-amber-400"
                }`}
              >
                {freshnessPercent}%
              </span>
              <span className="text-xs text-text-muted font-mono">
                ({freshCount} fresh / {staleCount} stale)
              </span>
            </div>
            <div className="mt-2 text-[11px] text-text-secondary">
              {staleCount === 0
                ? "All documents aligned with build"
                : `${staleCount} documents flagged as outdated`}
            </div>
          </div>
        </div>
      </div>

      {/* ── Document List Table ───────────────────────────────── */}
      <div className="rounded-xl border border-border bg-surface-elevated overflow-hidden shadow-sm">
        <div className="p-4 border-b border-border flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <FileText className="w-4 h-4 text-accent" />
            <h2 className="text-sm font-semibold text-text-primary">
              Corpus Knowledge Base Documents
            </h2>
            <span className="px-2 py-0.5 rounded text-[11px] font-mono font-medium bg-surface-secondary text-text-muted border border-border">
              {filteredDocs.length} of {processedDocs.length} files
            </span>
          </div>

          {/* Table Controls: Search & Category Filter */}
          <div className="flex flex-wrap items-center gap-2.5">
            {/* Search filter */}
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-text-muted" />
              <input
                type="text"
                value={docFilter}
                onChange={(e) => setDocFilter(e.target.value)}
                placeholder="Filter files..."
                className="pl-8 pr-3 py-1.5 rounded-lg bg-surface border border-border text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-accent w-44"
              />
            </div>

            {/* Category pills */}
            <div className="flex items-center gap-1 bg-surface-secondary border border-border rounded-lg p-0.5 text-[11px]">
              <button
                onClick={() => setSelectedCategory("all")}
                className={`px-2 py-1 rounded transition-colors ${
                  selectedCategory === "all"
                    ? "bg-surface text-text-primary font-medium shadow-xs"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                All
              </button>
              <button
                onClick={() => setSelectedCategory("past_bug")}
                className={`px-2 py-1 rounded transition-colors ${
                  selectedCategory === "past_bug"
                    ? "bg-surface text-text-primary font-medium shadow-xs"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                Past Bugs
              </button>
              <button
                onClick={() => setSelectedCategory("app_flow")}
                className={`px-2 py-1 rounded transition-colors ${
                  selectedCategory === "app_flow"
                    ? "bg-surface text-text-primary font-medium shadow-xs"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                App Flows
              </button>
              <button
                onClick={() => setSelectedCategory("coding_standards")}
                className={`px-2 py-1 rounded transition-colors ${
                  selectedCategory === "coding_standards"
                    ? "bg-surface text-text-primary font-medium shadow-xs"
                    : "text-text-muted hover:text-text-primary"
                }`}
              >
                Standards
              </button>
            </div>
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="bg-surface-secondary/60 text-text-muted border-b border-border text-[11px] uppercase tracking-wider font-medium">
                <th className="py-2.5 px-4">Document File</th>
                <th className="py-2.5 px-4">Category</th>
                <th className="py-2.5 px-4">Chunks</th>
                <th className="py-2.5 px-4">Ingested At</th>
                <th className="py-2.5 px-4">Build Version</th>
                <th className="py-2.5 px-4">Staleness Status (FR20)</th>
                <th className="py-2.5 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {filteredDocs.length === 0 ? (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-text-muted">
                    {processedDocs.length === 0
                      ? "No documents indexed yet. Click 'Re-Index Corpus' to initialize vector embeddings."
                      : "No documents matching the active filter."}
                  </td>
                </tr>
              ) : (
                filteredDocs.map((doc, idx) => {
                  const typeInfo = getDocTypeBadge(doc.doc_type);
                  return (
                    <tr
                      key={idx}
                      className="hover:bg-surface-hover transition-colors group cursor-pointer"
                      onClick={() => openDocPreview(doc)}
                    >
                      {/* Document Name */}
                      <td className="py-3 px-4 font-mono font-medium text-text-primary">
                        <div className="flex items-center gap-2">
                          <FileText className="w-3.5 h-3.5 text-text-muted group-hover:text-accent transition-colors shrink-0" />
                          <span className="truncate max-w-[240px]">{doc.filename}</span>
                        </div>
                      </td>

                      {/* Doc Type Badge */}
                      <td className="py-3 px-4">
                        <span
                          className={`px-2 py-0.5 rounded text-[11px] font-medium border ${typeInfo.badge}`}
                        >
                          {typeInfo.label}
                        </span>
                        <div className="mt-1 text-[10px] font-mono text-text-muted" title="Target origin this document applies to">
                          {doc.applies_to && doc.applies_to !== "*" ? doc.applies_to : "all targets"}
                        </div>
                      </td>

                      {/* Chunks */}
                      <td className="py-3 px-4 font-mono text-text-secondary font-medium">
                        {doc.chunk_count} {doc.chunk_count === 1 ? "chunk" : "chunks"}
                      </td>

                      {/* Ingestion Timestamp */}
                      <td className="py-3 px-4 text-text-muted font-mono text-[11px]">
                        <div className="flex items-center gap-1.5">
                          <Clock className="w-3 h-3 text-text-muted shrink-0" />
                          <span>{formatDate(doc.ingested_at)}</span>
                        </div>
                      </td>

                      {/* Build Version */}
                      <td className="py-3 px-4 font-mono text-text-secondary">
                        v{doc.build_version}
                      </td>

                      {/* Staleness Indicator */}
                      <td className="py-3 px-4">
                        {doc.is_stale ? (
                          <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/20" title={doc.staleness_warning || "Stale"}>
                            <AlertTriangle className="w-3 h-3 text-amber-500 shrink-0" />
                            <span>Stale Warning</span>
                          </div>
                        ) : (
                          <div className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/20">
                            <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 shrink-0"></span>
                            <span>Fresh & Verified</span>
                          </div>
                        )}
                      </td>

                      {/* Actions */}
                      <td className="py-3 px-4 text-right">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            openDocPreview(doc);
                          }}
                          className="px-2.5 py-1 rounded bg-surface border border-border hover:bg-surface-hover text-text-secondary hover:text-text-primary text-[11px] font-medium transition-colors cursor-pointer"
                        >
                          Inspect Chunks
                        </button>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* ── Live Knowledge Base Query Sandbox ─────────────────── */}
      <div className="rounded-xl border border-border bg-surface-elevated p-5 space-y-4 shadow-sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-border pb-3">
          <div className="flex items-center gap-2.5">
            <Sparkles className="w-4 h-4 text-accent" />
            <h2 className="text-sm font-semibold text-text-primary">
              Vector Semantic Retrieval Sandbox
            </h2>
            <span className="text-[11px] text-text-muted font-mono">
              Cosine Similarity Search (top_k=4)
            </span>
          </div>
          <span className="text-xs text-text-muted">
            Directly evaluates how the agent grounds scenarios & investigations
          </span>
        </div>

        {/* Quick Prompt Suggestions */}
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-xs text-text-muted flex items-center gap-1 mr-1">
            <Filter className="w-3 h-3" /> Sample queries:
          </span>
          {quickSearchPrompts.map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => {
                setSearchQuery(prompt);
                handleSearch(undefined, prompt);
              }}
              className="px-2.5 py-1 rounded-md text-[11px] font-mono bg-surface-secondary border border-border text-text-secondary hover:text-text-primary hover:border-border-active transition-colors cursor-pointer"
            >
              {prompt}
            </button>
          ))}
        </div>

        {/* Search Input Bar */}
        <form onSubmit={handleSearch} className="flex gap-2">
          <div className="relative flex-1">
            <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="e.g. login form selector changed or session timeout..."
              className="w-full pl-10 pr-4 py-2 rounded-lg bg-surface border border-border text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-accent"
            />
          </div>
          <button
            type="submit"
            disabled={querying || !searchQuery.trim()}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium transition-all cursor-pointer shadow-sm shrink-0 disabled:opacity-50"
          >
            {querying ? (
              <RefreshCw className="w-3.5 h-3.5 animate-spin" />
            ) : (
              <Search className="w-3.5 h-3.5" />
            )}
            <span>{querying ? "Searching..." : "Retrieve Vectors"}</span>
          </button>
        </form>

        {/* Search Results Display */}
        {hasSearched && (
          <div className="space-y-3 pt-2">
            <div className="flex items-center justify-between text-xs text-text-muted border-b border-border pb-2">
              <span className="font-medium text-text-primary">
                Retrieved {searchResults.length} matching vector chunks for "{searchQuery}"
              </span>
              <span className="text-[11px] font-mono">
                Model: sentence-transformers/all-MiniLM-L6-v2
              </span>
            </div>

            {searchResults.length === 0 ? (
              <div className="p-8 rounded-lg border border-dashed border-border text-center text-text-muted text-xs">
                No matching chunks found in the vector index. Try modifying query keywords.
              </div>
            ) : (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {searchResults.map((chunk, idx) => {
                  const similarityPct = (chunk.score * 100).toFixed(1);
                  return (
                    <div
                      key={idx}
                      className="p-3.5 rounded-lg border border-border bg-surface flex flex-col justify-between space-y-3 hover:border-border-active transition-colors"
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2 mb-2 pb-2 border-b border-border">
                          <span className="font-mono text-xs font-semibold text-accent truncate">
                            {chunk.source}
                          </span>
                          <div className="flex items-center gap-1.5 shrink-0">
                            <span className="text-[10px] font-mono font-semibold text-cyan-700 dark:text-cyan-400 bg-cyan-500/10 px-1.5 py-0.5 rounded border border-cyan-500/20">
                              Sim: {similarityPct}%
                            </span>
                            {chunk.is_stale ? (
                              <span className="text-[10px] font-medium text-amber-700 dark:text-amber-400 bg-amber-500/10 px-1.5 py-0.5 rounded border border-amber-500/20 flex items-center gap-1">
                                <AlertTriangle className="w-2.5 h-2.5" /> Stale
                              </span>
                            ) : (
                              <span className="text-[10px] font-medium text-emerald-700 dark:text-emerald-400 bg-emerald-500/10 px-1.5 py-0.5 rounded border border-emerald-500/20">
                                Fresh
                              </span>
                            )}
                          </div>
                        </div>

                        {/* Chunk Content */}
                        <div className="relative group">
                          <p className="text-xs text-text-secondary font-mono leading-relaxed bg-surface-secondary p-3 rounded border border-border overflow-x-auto whitespace-pre-wrap max-h-44 text-[11px]">
                            {chunk.content}
                          </p>
                          <button
                            onClick={() => copyToClipboard(chunk.content, false, idx)}
                            className="absolute top-2 right-2 p-1.5 rounded bg-surface border border-border text-text-muted hover:text-text-primary opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer shadow-xs"
                            title="Copy chunk text"
                          >
                            {copiedChunkIdx === idx ? (
                              <Check className="w-3.5 h-3.5 text-success" />
                            ) : (
                              <Copy className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </div>
                      </div>

                      {chunk.staleness_warning && (
                        <p className="text-[11px] text-amber-700 dark:text-amber-400 bg-amber-500/10 p-2 rounded border border-amber-500/20 font-medium flex items-center gap-1.5">
                          <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-amber-500" />
                          <span>{chunk.staleness_warning}</span>
                        </p>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* ── Remote API Authentication (Session-Only) ──────────── */}
      <div className="rounded-xl border border-border bg-surface-elevated p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-border">
          <div className="flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-accent" />
            <div>
              <h2 className="text-sm font-semibold text-text-primary">
                API Authentication Key (Remote Access)
              </h2>
              <p className="text-xs text-text-muted">
                Required only when accessing destructive or execution routes from outside localhost. Stored solely in browser sessionStorage and never bundled into build artifacts.
              </p>
            </div>
          </div>
          <span
            className={`text-[11px] font-mono px-2 py-0.5 rounded border self-start sm:self-auto ${
              hasStoredApiKey
                ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20"
                : "bg-surface-secondary text-text-muted border-border"
            }`}
          >
            {hasStoredApiKey ? "Session Key Active" : "Localhost / Unset"}
          </span>
        </div>

        <form onSubmit={handleSaveApiKey} className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-end">
          <div className="flex-1">
            <label htmlFor="api-key-input" className="block text-xs font-medium text-text-secondary mb-1">
              X-API-Key Header Value
            </label>
            <input
              id="api-key-input"
              type="password"
              autoComplete="off"
              value={apiKeyInput}
              onChange={(e) => setApiKeyInput(e.target.value)}
              placeholder="Enter backend API_KEY for non-localhost sessions..."
              className="w-full px-3 py-1.5 text-xs rounded-lg bg-surface border border-border text-text-primary font-mono placeholder:text-text-muted focus:outline-none focus:border-border-strong"
            />
          </div>
          <div className="flex items-center gap-2">
            <button
              type="submit"
              className="py-1.5 px-3.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium transition-colors cursor-pointer"
            >
              Save Session Key
            </button>
            {hasStoredApiKey && (
              <button
                type="button"
                onClick={handleClearApiKey}
                className="py-1.5 px-3 rounded-lg border border-border bg-surface hover:bg-surface-hover text-xs font-medium text-text-secondary hover:text-text-primary transition-colors cursor-pointer"
              >
                Clear
              </button>
            )}
          </div>
        </form>
      </div>

      {/* ── Target Environments Manager (FR8 Allow-List) ─────── */}
      <div className="rounded-xl border border-border bg-surface-elevated p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-border">
          <div className="flex items-center gap-2">
            <Globe className="w-4 h-4 text-accent" />
            <div>
              <h2 className="text-sm font-semibold text-text-primary">
                Target Environments (FR8 Allow-List)
              </h2>
              <p className="text-xs text-text-muted">
                Authorize permitted non-production origins without restarting the server. Unsafe schemes, metadata IPs, and blocked production domains remain enforced.
              </p>
            </div>
          </div>
          <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20 flex items-center gap-1 self-start sm:self-auto">
            <ShieldCheck className="w-3 h-3" />
            {environments.length} Authorized
          </span>
        </div>

        <form onSubmit={handleAddEnvironment} className="grid grid-cols-1 md:grid-cols-12 gap-3 items-end">
          <div className="md:col-span-12">
            <label htmlFor="env-admin-key" className="block text-xs font-medium text-text-secondary mb-1">
              Admin key (ADMIN_API_KEY from backend/.env — required to add or remove environments; not stored)
            </label>
            <input
              id="env-admin-key"
              type="password"
              autoComplete="off"
              value={adminKey}
              onChange={(e) => setAdminKey(e.target.value)}
              placeholder="X-Admin-Key"
              className="w-full md:w-80 px-3 py-1.5 text-xs rounded-lg bg-surface border border-border text-text-primary font-mono placeholder:text-text-muted focus:outline-none focus:border-border-strong"
            />
          </div>
          <div className="md:col-span-6">
            <label htmlFor="env-url-input" className="block text-xs font-medium text-text-secondary mb-1">
              Target Origin / URL (http:// or https://)
            </label>
            <input
              id="env-url-input"
              type="url"
              value={newEnvUrl}
              onChange={(e) => setNewEnvUrl(e.target.value)}
              placeholder="https://staging.yourapp.com"
              className="w-full px-3 py-1.5 text-xs rounded-lg bg-surface border border-border text-text-primary font-mono placeholder:text-text-muted focus:outline-none focus:border-border-strong"
              required
            />
          </div>
          <div className="md:col-span-3">
            <label htmlFor="env-label-input" className="block text-xs font-medium text-text-secondary mb-1">
              Environment Label (Optional)
            </label>
            <input
              id="env-label-input"
              type="text"
              value={newEnvLabel}
              onChange={(e) => setNewEnvLabel(e.target.value)}
              placeholder="e.g. QA Staging"
              className="w-full px-3 py-1.5 text-xs rounded-lg bg-surface border border-border text-text-primary placeholder:text-text-muted focus:outline-none focus:border-border-strong"
            />
          </div>
          <div className="md:col-span-3">
            <button
              type="submit"
              disabled={addingEnv || !newEnvUrl.trim() || !adminKey.trim()}
              className="w-full py-1.5 px-3 rounded-lg bg-accent hover:bg-accent-hover text-white text-xs font-medium flex items-center justify-center gap-1.5 transition-colors cursor-pointer disabled:opacity-60"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>{addingEnv ? "Authorizing..." : "Authorize Origin"}</span>
            </button>
          </div>
        </form>

        <div className="divide-y divide-border rounded-lg border border-border bg-surface overflow-hidden">
          {environments.length === 0 ? (
            <div className="p-4 text-xs text-text-muted text-center">
              No authorized test environments configured.
            </div>
          ) : (
            environments.map((env) => (
              <div key={env.id} className="flex items-center justify-between gap-3 px-4 py-2.5 text-xs">
                <div className="min-w-0 flex items-center gap-2.5">
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-mono uppercase border ${
                      env.source === "env"
                        ? "bg-surface-elevated text-text-muted border-border"
                        : "bg-accent/10 text-accent border-accent/20"
                    }`}
                  >
                    {env.source}
                  </span>
                  <span className="font-mono text-text-primary font-medium truncate">
                    {env.origin}
                  </span>
                  {env.label && (
                    <span className="text-text-muted text-[11px] hidden sm:inline">
                      · {env.label}
                    </span>
                  )}
                </div>
                {env.source === "ui" ? (
                  <button
                    type="button"
                    onClick={() => handleDeleteEnvironment(env.id, env.origin)}
                    className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] text-rose-600 dark:text-rose-400 hover:bg-rose-500/10 transition-colors cursor-pointer shrink-0"
                    aria-label={`Remove ${env.origin}`}
                  >
                    <Trash2 className="w-3 h-3" />
                    <span>Remove</span>
                  </button>
                ) : (
                  <span className="text-[10px] font-mono text-text-muted shrink-0">
                    Managed in .env
                  </span>
                )}
              </div>
            ))
          )}
        </div>

        {blockedDomains.length > 0 && (
          <p className="text-[11px] text-text-muted font-mono">
            Blocked production domains: {blockedDomains.join(", ")}
          </p>
        )}
      </div>

      {/* ── Document Chunks Inspection Modal ─────────────────── */}
      {selectedDoc && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-in fade-in duration-150">
          <div className="w-full max-w-3xl max-h-[85vh] rounded-xl border border-border bg-surface-elevated flex flex-col shadow-2xl overflow-hidden">
            {/* Modal Header */}
            <div className="p-4 border-b border-border flex items-center justify-between bg-surface-secondary/40">
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 rounded-lg bg-surface border border-border flex items-center justify-center text-accent">
                  <FileText className="w-4 h-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-text-primary font-mono">
                    {selectedDoc.filename}
                  </h3>
                  <div className="flex items-center gap-2 text-[11px] text-text-muted mt-0.5 font-mono">
                    <span>Category: {selectedDoc.doc_type}</span>
                    <span>·</span>
                    <span>Ingested: {formatDate(selectedDoc.ingested_at)}</span>
                    <span>·</span>
                    <span>Build: v{selectedDoc.build_version}</span>
                  </div>
                </div>
              </div>
              <button
                onClick={() => setSelectedDoc(null)}
                className="p-1.5 rounded-lg bg-surface border border-border hover:bg-surface-hover text-text-muted hover:text-text-primary transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-5 overflow-y-auto space-y-4">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-semibold text-text-primary uppercase tracking-wide">
                  Document Chunks ({selectedDoc.chunk_count})
                </h4>
                {selectedDoc.is_stale ? (
                  <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-amber-500/10 text-amber-700 dark:text-amber-400 border border-amber-500/20 flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-500" />
                    <span>{selectedDoc.staleness_warning || "Chunk is stale"}</span>
                  </span>
                ) : (
                  <span className="px-2 py-0.5 rounded text-[11px] font-medium bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-500/20 flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                    <span>Fresh & Aligned with Target</span>
                  </span>
                )}
              </div>

              {loadingDocChunks ? (
                <div className="py-12 text-center text-text-muted flex items-center justify-center gap-2 text-xs">
                  <RefreshCw className="w-4 h-4 animate-spin text-accent" />
                  <span>Loading chunk embeddings from ChromaDB...</span>
                </div>
              ) : previewChunks.length > 0 ? (
                <div className="space-y-3">
                  {previewChunks.map((chunk, idx) => (
                    <div
                      key={idx}
                      className="p-3 rounded-lg border border-border bg-surface space-y-2 text-xs font-mono group"
                    >
                      <div className="flex items-center justify-between text-[11px] text-text-muted pb-1.5 border-b border-border">
                        <span className="font-semibold text-accent">
                          Chunk #{idx + 1}
                        </span>
                        <div className="flex items-center gap-2">
                          <span className="text-[10px] text-text-muted">
                            {chunk.content.length} chars
                          </span>
                          <button
                            onClick={() => copyToClipboard(chunk.content, true, idx)}
                            className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-surface-secondary border border-border hover:bg-surface-hover text-text-secondary text-[10px] transition-colors cursor-pointer"
                          >
                            {copiedModalChunkIdx === idx ? (
                              <>
                                <Check className="w-2.5 h-2.5 text-success" />
                                <span>Copied</span>
                              </>
                            ) : (
                              <>
                                <Copy className="w-2.5 h-2.5" />
                                <span>Copy</span>
                              </>
                            )}
                          </button>
                        </div>
                      </div>
                      <p className="text-text-primary whitespace-pre-wrap leading-relaxed text-[11px] bg-surface-secondary p-2.5 rounded border border-border">
                        {chunk.content}
                      </p>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-8 rounded-lg border border-dashed border-border text-xs font-mono text-text-muted text-center">
                  Vector chunk contents loaded from corpus catalog file: {selectedDoc.filename}
                </div>
              )}
            </div>

            {/* Modal Footer */}
            <div className="p-3 border-t border-border bg-surface-secondary/40 flex items-center justify-between text-xs text-text-muted">
              <span>Source path: {selectedDoc.source}</span>
              <button
                onClick={() => setSelectedDoc(null)}
                className="px-3 py-1.5 rounded-lg bg-surface border border-border hover:bg-surface-hover text-text-primary text-xs font-medium cursor-pointer"
              >
                Close Inspector
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
