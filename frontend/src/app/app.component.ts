import { Component, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { AuthService } from './core/auth.service';
import { AuthModalComponent, InstallModalComponent, NavbarComponent, ToastsComponent } from './shared/layout.components';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, NavbarComponent, AuthModalComponent, InstallModalComponent, ToastsComponent],
  template: `
    <app-navbar />
    <router-outlet />
    <app-auth-modal />
    <app-install-modal />
    <app-toasts />
  `,
})
export class AppComponent {
  constructor() {
    inject(AuthService).loadUser().subscribe();
  }
}
