import { Pipe, PipeTransform } from '@angular/core';

/**
 * Parse an ISO/timestamp string safely into a Date, treating timezone-naive
 * ISO strings (common from Python/FastAPI/MongoDB) as UTC so the browser
 * accurately converts them into the user's local timezone.
 */
export function parseUtcDate(value?: string | number | Date | null): Date | null {
  if (value === null || value === undefined || value === '') return null;
  if (value instanceof Date) return isNaN(value.getTime()) ? null : value;
  if (typeof value === 'number') {
    const dt = new Date(value);
    return isNaN(dt.getTime()) ? null : dt;
  }

  const raw = String(value).trim();
  if (!raw) return null;

  // Date-only strings (YYYY-MM-DD) represent calendar dates without timezone shift
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    const [y, m, d] = raw.split('-').map(Number);
    return new Date(y, m - 1, d);
  }

  let normalized = raw.includes(' ') && !raw.includes('T') ? raw.replace(' ', 'T') : raw;
  const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(normalized);
  if (!hasTimezone && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(normalized)) {
    normalized += 'Z';
  }

  const dt = new Date(normalized);
  return isNaN(dt.getTime()) ? null : dt;
}

export function formatLocalDate(
  value?: string | number | Date | null,
  fallback: string = '—'
): string {
  const dt = parseUtcDate(value);
  if (!dt) return fallback;
  return dt.toLocaleDateString('en-US', {
    month: 'short',
    day: '2-digit',
    year: 'numeric'
  });
}

export function formatLocalTime(
  value?: string | number | Date | null,
  fallback: string = 'Just now',
  includeSeconds: boolean = false
): string {
  const dt = parseUtcDate(value);
  if (!dt) return fallback;
  return dt.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    ...(includeSeconds ? { second: '2-digit' } : {}),
    hour12: true
  });
}

export function formatLocalDateTime(
  value?: string | number | Date | null,
  fallback: string = 'Recent',
  includeSeconds: boolean = false
): string {
  const dt = parseUtcDate(value);
  if (!dt) return fallback;
  const datePart = dt.toLocaleDateString('en-US', {
    month: 'short',
    day: '2-digit',
    year: 'numeric'
  });
  const timePart = dt.toLocaleTimeString('en-US', {
    hour: '2-digit',
    minute: '2-digit',
    ...(includeSeconds ? { second: '2-digit' } : {}),
    hour12: true
  });
  return `${datePart} · ${timePart}`;
}

@Pipe({
  name: 'appDate',
  standalone: true
})
export class AppDatePipe implements PipeTransform {
  transform(
    value?: string | number | Date | null,
    mode: 'datetime' | 'date' | 'time' | 'datetime-seconds' = 'datetime',
    fallback: string = '—'
  ): string {
    if (mode === 'date') return formatLocalDate(value, fallback);
    if (mode === 'time') return formatLocalTime(value, fallback);
    if (mode === 'datetime-seconds') return formatLocalDateTime(value, fallback, true);
    return formatLocalDateTime(value, fallback, false);
  }
}
