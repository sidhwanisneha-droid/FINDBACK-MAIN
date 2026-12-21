const API_BASE = "";

export function getToken(): string | null {
  return localStorage.getItem("findback_token");
}

export function setToken(token: string) {
  localStorage.setItem("findback_token", token);
}

export function removeToken() {
  localStorage.removeItem("findback_token");
}

export async function apiRequest<T = any>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();

  const headers: Record<string, string> = {
    ...((options.headers as Record<string, string>) || {}),
  };

  if (token && !headers["Authorization"]) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  // If not FormData, set Content-Type JSON
  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorMsg = `HTTP Error ${response.status}`;

    try {
      const data = await response.json();

      if (Array.isArray(data.detail)) {
        errorMsg = data.detail
          .map(
            (err: any) =>
              err.msg ||
              err.message ||
              JSON.stringify(err)
          )
          .join(", ");
      } else if (typeof data.detail === "string") {
        errorMsg = data.detail;
      } else if (typeof data.message === "string") {
        errorMsg = data.message;
      } else if (data.detail) {
        errorMsg = JSON.stringify(data.detail);
      }
    } catch (_) {
      // Keep the default HTTP error message
    }

    throw new Error(errorMsg);
  }

  return response.json();
}