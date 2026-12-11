import { Component, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api } from '../api';

@Component({
  selector: 'app-login',
  imports: [FormsModule],
  template: `
    <div class="center">
      <form class="card box" (ngSubmit)="submit()">
        <h1>GRH</h1>
        <p class="muted">{{ api.needsSetup() ? 'Première utilisation : créez le compte administrateur.' : 'Connectez-vous pour continuer.' }}</p>
        @if (api.needsSetup()) { <label>Nom complet<input name="fn" [(ngModel)]="fullName" required minlength="2" /></label> }
        <label>Identifiant<input name="u" [(ngModel)]="username" required autocomplete="username" /></label>
        <label>Mot de passe<input type="password" name="p" [(ngModel)]="password" required autocomplete="current-password" /></label>
        @if (api.needsSetup()) { <p class="muted small">10 caractères minimum, avec des lettres et des chiffres.</p> }
        <button class="primary" [disabled]="busy()">{{ api.needsSetup() ? 'Créer le compte' : 'Se connecter' }}</button>
      </form>
    </div>
  `,
  styles: [`.center { min-height: 100vh; display: grid; place-items: center; } .box { width: 360px; display: flex; flex-direction: column; gap: 12px; margin: 0; } h1 { margin: 0; }`],
})
export class Login {
  api = inject(Api);
  username = ''; password = ''; fullName = '';
  busy = signal(false);

  async submit() {
    this.busy.set(true);
    try {
      if (this.api.needsSetup()) await this.api.post('/api/auth/setup', { username: this.username, password: this.password, full_name: this.fullName });
      else await this.api.post('/api/auth/login', { username: this.username, password: this.password });
      this.password = '';
      await this.api.refresh();
    } catch { /* message déjà affiché */ } finally { this.busy.set(false); }
  }
}
