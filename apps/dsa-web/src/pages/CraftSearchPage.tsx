import type React from 'react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Loader2, Search } from 'lucide-react';
import {
  craftExactSearch,
  craftSemanticSearch,
  getCraftStatus,
  listCraftFolders,
  type CraftExactHit,
  type CraftFolder,
  type CraftSemanticHit,
  type CraftStatusResponse,
} from '../api/craftSearch';
import { createParsedApiError, getParsedApiError, type ParsedApiError } from '../api/error';
import { ApiErrorAlert, Card, EmptyState } from '../components/common';

type SearchMode = 'exact' | 'semantic';

function hitTitle(hit: CraftExactHit): string {
  const t = hit.title;
  if (typeof t === 'string' && t.trim()) return t;
  const docId = hit.documentId;
  if (typeof docId === 'string') return docId;
  return '（无标题）';
}

function hitSnippet(hit: CraftExactHit): string {
  const md = hit.markdown;
  if (typeof md === 'string' && md.trim()) return md;
  const raw = hit.raw;
  if (raw && typeof raw === 'object' && 'text' in raw) {
    const tx = (raw as { text?: unknown }).text;
    if (typeof tx === 'string') return tx;
  }
  return '';
}

const CraftSearchPage: React.FC = () => {
  const [status, setStatus] = useState<CraftStatusResponse | null>(null);
  const [folders, setFolders] = useState<CraftFolder[]>([]);
  const [folderId, setFolderId] = useState<string>('');
  const [mode, setMode] = useState<SearchMode>('exact');
  const [exactQuery, setExactQuery] = useState('');
  const [semanticQuery, setSemanticQuery] = useState('');
  const [exactResults, setExactResults] = useState<CraftExactHit[]>([]);
  const [semanticResults, setSemanticResults] = useState<CraftSemanticHit[]>([]);
  const [loading, setLoading] = useState(false);
  const [initError, setInitError] = useState<ParsedApiError | null>(null);
  const [searchError, setSearchError] = useState<ParsedApiError | null>(null);

  const configured = status && 'configured' in status && status.configured;

  const loadBootstrap = useCallback(async () => {
    setInitError(null);
    try {
      const [st, fd] = await Promise.all([getCraftStatus(), listCraftFolders()]);
      setStatus(st);
      setFolders(fd.folders ?? []);
    } catch (err) {
      setInitError(getParsedApiError(err));
    }
  }, []);

  useEffect(() => {
    void loadBootstrap();
  }, [loadBootstrap]);

  const folderOptions = useMemo(() => {
    const skip = new Set(['unsorted', 'daily_notes', 'trash', 'templates']);
    return folders.filter((f) => !skip.has(f.id));
  }, [folders]);

  const runSearch = async () => {
    setSearchError(null);
    setExactResults([]);
    setSemanticResults([]);
    if (!configured) return;

    const scope =
      folderId.trim() === ''
        ? {}
        : {
            folderIds: [folderId.trim()],
          };

    setLoading(true);
    try {
      if (mode === 'exact') {
        const q = exactQuery.trim();
        if (!q) {
          setSearchError(
            createParsedApiError({ title: '输入无效', message: '请输入要匹配的关键词', category: 'missing_params' })
          );
          return;
        }
        const rows = await craftExactSearch({ query: q, ...scope, fetchBlocks: true });
        setExactResults(rows);
      } else {
        const q = semanticQuery.trim();
        if (!q) {
          setSearchError(
            createParsedApiError({ title: '输入无效', message: '请输入自然语言查询', category: 'missing_params' })
          );
          return;
        }
        const rows = await craftSemanticSearch({
          query: q,
          ...scope,
          topK: 20,
          maxDocuments: 100,
        });
        setSemanticResults(rows);
      }
    } catch (err) {
      setSearchError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-4xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      <div className="flex flex-col gap-2">
        <h1 className="text-xl font-semibold text-foreground">Craft 文档搜索</h1>
        <p className="text-sm text-secondary-text">
          通过后端代理调用 Craft MCP：精确搜索使用空间级关键词匹配；语义搜索使用 OpenAI 兼容的向量接口，在块级别按相似度排序。
        </p>
      </div>

      {initError ? (
        <ApiErrorAlert error={initError} />
      ) : null}

      <Card className="space-y-4 p-5">
        {!status ? (
          <div className="flex items-center gap-2 text-sm text-secondary-text">
            <Loader2 className="h-4 w-4 animate-spin" />
            正在检查连接…
          </div>
        ) : !configured ? (
          <p className="text-sm text-amber-600 dark:text-amber-400">
            服务端未配置 CRAFT_MCP_URL。请在运行 API 的环境中设置 Craft 工作流 MCP 链接后重试。
          </p>
        ) : (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-secondary-text">文件夹范围（可选）</span>
                <select
                  className="input-surface input-focus-glow h-11 rounded-xl border bg-transparent px-3 text-sm"
                  value={folderId}
                  onChange={(e) => setFolderId(e.target.value)}
                >
                  <option value="">整个空间</option>
                  {folderOptions.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                      {typeof f.documentCount === 'number' ? `（${f.documentCount}）` : ''}
                    </option>
                  ))}
                </select>
              </label>

              <div className="flex flex-col gap-1 text-sm">
                <span className="text-secondary-text">搜索模式</span>
                <div className="flex h-11 items-center gap-4 rounded-xl border border-border/70 px-3">
                  <label className="flex cursor-pointer items-center gap-2">
                    <input
                      type="radio"
                      name="craft-mode"
                      checked={mode === 'exact'}
                      onChange={() => setMode('exact')}
                    />
                    精确 / 关键词
                  </label>
                  <label className="flex cursor-pointer items-center gap-2">
                    <input
                      type="radio"
                      name="craft-mode"
                      checked={mode === 'semantic'}
                      onChange={() => setMode('semantic')}
                    />
                    语义（向量）
                  </label>
                </div>
              </div>
            </div>

            {mode === 'exact' ? (
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-secondary-text">关键词（Craft include，子串匹配）</span>
                <input
                  className="input-surface input-focus-glow h-11 rounded-xl border bg-transparent px-3 text-sm"
                  value={exactQuery}
                  onChange={(e) => setExactQuery(e.target.value)}
                  placeholder="例如：会议纪要"
                  onKeyDown={(e) => {
                    if (e.key === 'Enter') void runSearch();
                  }}
                />
              </label>
            ) : (
              <label className="flex flex-col gap-1 text-sm">
                <span className="text-secondary-text">自然语言查询</span>
                <textarea
                  className="input-surface input-focus-glow min-h-[88px] rounded-xl border bg-transparent px-3 py-2 text-sm"
                  value={semanticQuery}
                  onChange={(e) => setSemanticQuery(e.target.value)}
                  placeholder="描述你想找的意思，例如：上周讨论的发布排期风险"
                />
              </label>
            )}

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                className="btn-primary inline-flex items-center gap-2"
                disabled={loading}
                onClick={() => void runSearch()}
              >
                {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
                搜索
              </button>
              <span className="text-xs text-secondary-text">
                语义搜索可能较慢：会拉取多篇文档的块并调用嵌入接口。
              </span>
            </div>
          </>
        )}
      </Card>

      {searchError ? <ApiErrorAlert error={searchError} /> : null}

      {mode === 'exact' && exactResults.length > 0 ? (
        <Card className="divide-y divide-border/60 p-0">
          {exactResults.map((hit, idx) => (
            <div key={`${String(hit.documentId)}-${idx}`} className="space-y-1 px-5 py-4">
              <p className="text-sm font-medium text-foreground">{hitTitle(hit)}</p>
              <p className="font-mono text-xs text-secondary-text">文档 ID：{String(hit.documentId ?? '')}</p>
              {hitSnippet(hit) ? (
                <p className="text-sm leading-relaxed text-foreground/90">{hitSnippet(hit)}</p>
              ) : null}
            </div>
          ))}
        </Card>
      ) : null}

      {mode === 'exact' && !loading && exactQuery && exactResults.length === 0 && configured && !searchError ? (
        <EmptyState title="无精确匹配结果" description="尝试缩短关键词，或改用语义搜索。" />
      ) : null}

      {mode === 'semantic' && semanticResults.length > 0 ? (
        <Card className="divide-y divide-border/60 p-0">
          {semanticResults.map((hit) => (
            <div key={`${hit.documentId}-${hit.blockId}`} className="space-y-1 px-5 py-4">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="text-sm font-medium text-foreground">
                  {hit.documentTitle?.trim() || hit.documentId}
                </p>
                <span className="text-xs tabular-nums text-cyan">相似度 {hit.score.toFixed(4)}</span>
              </div>
              <p className="font-mono text-xs text-secondary-text">
                块 {hit.blockId}
                {hit.blockType ? ` · ${hit.blockType}` : ''}
              </p>
              <p className="text-sm leading-relaxed text-foreground/90 whitespace-pre-wrap">{hit.markdown}</p>
            </div>
          ))}
        </Card>
      ) : null}

      {mode === 'semantic' && !loading && semanticQuery && semanticResults.length === 0 && configured && !searchError ? (
        <EmptyState title="无语义匹配结果" description="可调小文件夹范围或换种表述再试。" />
      ) : null}
    </div>
  );
};

export default CraftSearchPage;
