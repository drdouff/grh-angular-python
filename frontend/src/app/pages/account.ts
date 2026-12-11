import { Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api } from '../api';

@Component({
  selector: 'app-account',
  imports: [FormsModule],
  template: `
    <h2>Mon compte</h2>
    <div class="card">
      <p><b>{{ api.user()?.full_name }}</b> — {{ api.user()?.role_label }} <span class="muted">({{ api.user()?.username }})</span></p>
      <h3>Changer mon mot de passe</h3>
      <form class="row" (ngSubmit)="change()">
        <input name="c" type="password" placeholder="Mot de passe actuel" [(ngModel)]="current" required autocomplete="current-password" />
        <input name="n" type="password" placeholder="Nouveau mot de passe" [(ngModel)]="next" required autocomplete="new-password" />
        <button class="primary">Modifier</button>
      </form>
    </div>
  `,
})
export class Account {
  api = inject(Api);
  current = ''; next = '';
  async change() {
    await this.api.post('/api/auth/password', { current: this.current, new: this.next });
    this.current = this.next = '';
    this.api.notify('Mot de passe modifié.');
  }
}
