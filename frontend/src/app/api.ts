import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

export interface User { id: number; username: string; full_name: string; role: string; role_label: string }
export interface Toast { id: number; text: string; error: boolean }

@Injectable({ providedIn: 'root' })
export class Api {
  private http = inject(HttpClient);
  toasts = signal<Toast[]>([]);
  user = signal<User | null>(null);
  needsSetup = signal(false);
  desktop = signal(false);
  loaded = signal(false);
  canWrite = computed(() => ['ADMIN', 'RH'].includes(this.user()?.role ?? ''));
  isAdmin = computed(() => this.user()?.role === 'ADMIN');

  async refresh() {
    const s = await firstValueFrom(this.http.get<{ needs_setup: boolean; user: User | null; desktop: boolean }>('/api/auth/status'));
    this.needsSetup.set(s.needs_setup); this.user.set(s.user); this.desktop.set(s.desktop); this.loaded.set(true);
  }

  async logout() { await this.post('/api/auth/logout'); await this.refresh(); }

  notify(text: string, error = false) {
    const id = Date.now() + Math.random();
    this.toasts.update((l) => [...l, { id, text, error }]);
    setTimeout(() => this.toasts.update((l) => l.filter((t) => t.id !== id)), 5000);
  }

  private async run<T>(p: Promise<T>): Promise<T> {
    try {
      return await p;
    } catch (e) {
      const err = e as HttpErrorResponse;
      if (err.status === 401 && this.user()) this.user.set(null); // session expirée → retour à l’écran de connexion
      const d = err.error?.detail;
      const msg = typeof d === 'string' ? d : Array.isArray(d) ? 'Données invalides : vérifiez les champs obligatoires.' : 'Erreur de communication avec l’application.';
      this.notify(msg, true);
      throw e;
    }
  }

  get<T>(url: string, params?: Record<string, string>) { return this.run(firstValueFrom(this.http.get<T>(url, { params }))); }
  post<T>(url: string, body: unknown = {}) { return this.run(firstValueFrom(this.http.post<T>(url, body))); }
  put<T>(url: string, body: unknown) { return this.run(firstValueFrom(this.http.put<T>(url, body))); }
  del<T>(url: string) { return this.run(firstValueFrom(this.http.delete<T>(url))); }
}

export const STATUTS = ['Actif', 'Suspendu', 'Démissionnaire', 'Licencié', 'Retraité', 'Archivé'];
export const fmt = (d?: string | null) => (d ? new Date(d + 'T00:00:00').toLocaleDateString('fr-FR') : '—');
