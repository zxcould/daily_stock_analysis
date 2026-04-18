import apiClient from './index';

export type CraftFolder = {
  id: string;
  name: string;
  documentCount?: number;
};

export type CraftDocument = {
  id: string;
  title?: string;
};

export type CraftExactHit = Record<string, unknown>;

export type CraftSemanticHit = {
  documentId: string;
  documentTitle?: string | null;
  blockId: string;
  blockType?: string | null;
  markdown: string;
  score: number;
};

export type CraftStatusResponse =
  | { configured: false; message: string }
  | { configured: true; connection?: unknown; reachable?: boolean; error?: string };

const longTimeout = { timeout: 180_000 };

export async function getCraftStatus(): Promise<CraftStatusResponse> {
  const { data } = await apiClient.get<CraftStatusResponse>('/api/v1/craft/status');
  return data;
}

export async function listCraftFolders(): Promise<{ folders: CraftFolder[] }> {
  const { data } = await apiClient.get<{ folders: CraftFolder[] }>('/api/v1/craft/folders', longTimeout);
  return data;
}

export async function listCraftDocuments(params?: { folderIds?: string[]; location?: string }): Promise<CraftDocument[]> {
  const { data } = await apiClient.get<CraftDocument[]>('/api/v1/craft/documents', {
    ...longTimeout,
    params: {
      folderIds: params?.folderIds,
      location: params?.location,
    },
    paramsSerializer: {
      indexes: null,
    },
  });
  return data;
}

export async function craftExactSearch(body: {
  query?: string;
  regexp?: string;
  regexps?: string[];
  folderIds?: string[];
  location?: string;
  documentIds?: string[];
  fetchBlocks?: boolean;
}): Promise<CraftExactHit[]> {
  const { data } = await apiClient.post<CraftExactHit[]>('/api/v1/craft/search/exact', body, longTimeout);
  return data;
}

export async function craftSemanticSearch(body: {
  query: string;
  folderIds?: string[];
  location?: string;
  documentIds?: string[];
  topK?: number;
  maxDocuments?: number;
  maxBlocksPerDoc?: number;
  batchSize?: number;
}): Promise<CraftSemanticHit[]> {
  const { data } = await apiClient.post<CraftSemanticHit[]>('/api/v1/craft/search/semantic', body, longTimeout);
  return data;
}
