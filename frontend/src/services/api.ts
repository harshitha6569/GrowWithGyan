const rawEnvBase = (import.meta.env.VITE_API_BASE_URL || '').trim().replace(/\/$/, '');

const resolveApiBase = (): string => {
  if (!rawEnvBase) return '/api';
  const withScheme = /^https?:\/\//i.test(rawEnvBase)
    ? rawEnvBase
    : /^(localhost|127\.0\.0\.1)(:|\/|$)/i.test(rawEnvBase)
      ? `http://${rawEnvBase}`
      : `https://${rawEnvBase}`;
  return withScheme.endsWith('/api') ? withScheme : `${withScheme}/api`;
};

const API_BASE = resolveApiBase();

async function parseErrorDetail(res: Response, fallback: string): Promise<string> {
  try {
    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const err = await res.json();
      return err?.detail || fallback;
    }
    const text = await res.text();
    return text.trim().slice(0, 200) || fallback;
  } catch {
    return fallback;
  }
}

async function requestJson<T = any>(
  path: string,
  init: RequestInit = {},
  fallbackError = 'Request failed'
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    throw new Error(await parseErrorDetail(res, fallbackError));
  }
  const text = await res.text();
  if (!text.trim()) {
    throw new Error(
      'Backend API returned an empty response. Check VITE_API_BASE_URL or Render API routing.'
    );
  }
  try {
    return JSON.parse(text) as T;
  } catch {
    throw new Error(
      'Backend API returned a non-JSON response. Please check your API server URL or wait a few seconds if it is waking up.'
    );
  }
}

export function getAuthHeader(): Record<string, string> {
  const token = localStorage.getItem('token');
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export const api = {
  // Auth
  async register(data: any) {
    return requestJson(
      '/auth/register',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      },
      'Registration failed'
    );
  },

  async login(data: any) {
    return requestJson(
      '/auth/login',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      },
      'Login failed'
    );
  },

  async getMe() {
    return requestJson(
      '/auth/me',
      { headers: { ...getAuthHeader() } },
      'Unauthorized'
    );
  },

  // Profile
  async getProfile() {
    return requestJson(
      '/profile',
      { headers: { ...getAuthHeader() } },
      'Failed to fetch profile'
    );
  },

  async updateProfile(data: any) {
    return requestJson(
      '/profile',
      {
        method: 'PUT',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify(data),
      },
      'Failed to update profile'
    );
  },

  // Prediction
  async predict(data: any) {
    return requestJson(
      '/recommendations/predict',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify(data),
      },
      'Prediction failed'
    );
  },

  async aiRecommend(data: any) {
    return requestJson(
      '/recommendations/ai-recommend',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify(data),
      },
      'AI recommendation failed'
    );
  },

  async getPredictionHistory() {
    return requestJson(
      '/recommendations/history',
      { headers: { ...getAuthHeader() } },
      'Failed to load history'
    );
  },

  // Colleges
  async getColleges(params: Record<string, string | number>) {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') query.append(k, String(v));
    });
    return requestJson(
      `/colleges?${query.toString()}`,
      {},
      'Failed to fetch colleges'
    );
  },

  async getCollegeDetails(id: number) {
    return requestJson(
      `/colleges/${id}`,
      {},
      'Failed to fetch college details'
    );
  },

  async compareColleges(items: any[]) {
    return requestJson(
      '/colleges/compare',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items }),
      },
      'Failed to compare colleges'
    );
  },

  // Saved Colleges
  async getSavedColleges() {
    return requestJson(
      '/saved-colleges',
      { headers: { ...getAuthHeader() } },
      'Failed to fetch saved colleges'
    );
  },

  async saveCollege(collegeId: number, branchId: number, notes?: string) {
    return requestJson(
      '/saved-colleges',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify({ college_id: collegeId, branch_id: branchId, notes }),
      },
      'Failed to save college'
    );
  },

  async deleteSavedCollege(savedId: number) {
    return requestJson(
      `/saved-colleges/${savedId}`,
      {
        method: 'DELETE',
        headers: { ...getAuthHeader() },
      },
      'Failed to remove saved college'
    );
  },

  // Chatbot
  async sendChatMessage(message: string, conversationId = 'default', language: 'en' | 'kn' = 'en') {
    return requestJson(
      '/chat',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...getAuthHeader(),
        },
        body: JSON.stringify({ message, conversation_id: conversationId, language }),
      },
      'Chatbot request failed'
    );
  },

  async getChatHistory(conversationId = 'default') {
    try {
      return await requestJson(
        `/chat/history/${conversationId}`,
        { headers: { ...getAuthHeader() } },
        'Failed to load chat history'
      );
    } catch {
      return [];
    }
  },

  // Metadata
  async getBranches() {
    return requestJson('/branches', {}, 'Failed to fetch branches');
  },

  async getCategories() {
    return requestJson('/categories', {}, 'Failed to fetch categories');
  },

  async getDistricts() {
    return requestJson('/districts', {}, 'Failed to fetch districts');
  },

  // Admin
  async getAdminStats() {
    return requestJson(
      '/admin/data-quality',
      { headers: { ...getAuthHeader() } },
      'Admin unauthorized'
    );
  },

  async getAdminDataSources() {
    return requestJson('/admin/data-sources', {}, 'Failed to fetch data sources');
  },

  async getImportLogs() {
    return requestJson(
      '/admin/imports',
      { headers: { ...getAuthHeader() } },
      'Failed to fetch import logs'
    );
  },

  async uploadDataset(formData: FormData) {
    return requestJson(
      '/admin/import',
      {
        method: 'POST',
        headers: { ...getAuthHeader() },
        body: formData,
      },
      'Upload failed'
    );
  }
};
