/**
 * API Configuration
 * Uses relative URLs in production (same host) or localhost in development
 */

const getApiUrl = (): string => {
  // Detect at runtime: if hostname is localhost, use localhost:8000
  if (typeof window !== 'undefined' && 
      (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')) {
    return 'http://localhost:8000';
  }
  
  // In production (Cloud Run), use relative URLs (same host as frontend)
  return '';
};

export const API_URL = getApiUrl();

/**
 * Read-only build flag. The public Cloudflare site is built with
 * REACT_APP_READ_ONLY=true: it only views data, so admin pages and actions
 * (channel management, fetching, Oscar exclusions) are left out.
 */
export const READ_ONLY = process.env.REACT_APP_READ_ONLY === 'true';
