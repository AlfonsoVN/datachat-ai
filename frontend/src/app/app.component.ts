import { Component, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { AuthService } from './core/auth.service';
import { AuthModalComponent, NavbarComponent, ToastsComponent } from './shared/layout.components';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, NavbarComponent, AuthModalComponent, ToastsComponent],
  template: `
    <app-navbar />
    <router-outlet />
    <app-auth-modal />
    <app-toasts />
  `,
})
export class AppComponent {
  constructor() {
    inject(AuthService).loadUser().subscribe();
  }
}
