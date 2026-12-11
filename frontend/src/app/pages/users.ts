import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Api } from '../api';

interface U { id: number; username: string; full_name: string; role: string; role_label: string; active: number }

@Component({
  selector: 'app-users',
  imports: [FormsModule],
  template: `
    <h2>Utilisateurs</h2>
    <form class="card row" (ngSubmit)="create()">
      <input name="fn" placeholder="Nom complet" [(ngModel)]="f.full_name" required />
      <input name="u" placeholder="Identifiant" [(ngModel)]="f.username" required />
      <input name="p" type="password" placeholder="Mot de passe (10+ car.)" [(ngModel)]="f.password" required autocomplete="new-password" />
      <select name="r" [(ngModel)]="f.role">
        <option value="RH">Responsable RH</option><option value="COMPTABLE">Comptable</option><option value="DIRECTEUR">Directeur</option><option value="ADMIN">Administrateur</option>
      </select>
      <button class="primary">Ajouter</button>
    </form>
    <p class="muted small">Administrateur et Responsable RH peuvent modifier les données ; Comptable et Directeur consultent et exportent les rapports. Seul l’administrateur gère les comptes.</p>
    <div class="card table-wrap">
      <table>
        <thead><tr><th>Identifiant</th><th>Nom</th><th>Profil</th><th>Statut</th><th></th></tr></thead>
        <tbody>
          @for (u of rows(); track u.id) {
            <tr><td>{{ u.username }}</td><td>{{ u.full_name }}</td><td>{{ u.role_label }}</td><td>{{ u.active ? 'Actif' : 'Désactivé' }}</td>
              <td class="act"><button class="ghost" (click)="toggle(u)">{{ u.active ? 'Désactiver' : 'Réactiver' }}</button></td></tr>
          }
        </tbody>
      </table>
    </div>
  `,
})
export class Users implements OnInit {
  private api = inject(Api);
  rows = signal<U[]>([]);
  f = { full_name: '', username: '', password: '', role: 'RH' };
  ngOnInit() { return this.load(); }
  async load() { this.rows.set(await this.api.get<U[]>('/api/users')); }
  async create() {
    await this.api.post('/api/users', this.f);
    this.api.notify('Utilisateur créé.');
    this.f = { full_name: '', username: '', password: '', role: 'RH' };
    await this.load();
  }
  async toggle(u: U) { await this.api.put(`/api/users/${u.id}/active`, { active: !u.active }); await this.load(); }
}
