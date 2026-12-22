import { Routes } from '@angular/router';
import { adminGuard, authGuard } from './core/services';

export const routes: Routes = [
  { path: '', loadComponent: () => import('./pages/home.component').then((m) => m.HomeComponent), title: 'DataChat AI' },
  { path: 'chat', loadComponent: () => import('./pages/chat.component').then((m) => m.ChatComponent), title: 'Chat · DataChat AI' },
  { path: 'chat/:id', loadComponent: () => import('./pages/chat.component').then((m) => m.ChatComponent), title: 'Chat · DataChat AI' },
  {
    path: 'connections',
    canActivate: [authGuard],
    title: 'Mis conexiones · DataChat AI',
    loadComponent: () => import('./pages/connections.component').then((m) => m.ConnectionsComponent),
  },
  {
    path: 'connections/new',
    canActivate: [authGuard],
    title: 'Nueva conexión · DataChat AI',
    loadComponent: () => import('./pages/connections.component').then((m) => m.ConnectionFormComponent),
  },
  {
    path: 'connections/:id/edit',
    canActivate: [authGuard],
    title: 'Editar conexión · DataChat AI',
    loadComponent: () => import('./pages/connections.component').then((m) => m.ConnectionFormComponent),
  },
  {
    path: 'admin',
    canActivate: [adminGuard],
    title: 'Administración · DataChat AI',
    loadComponent: () => import('./pages/admin.component').then((m) => m.AdminComponent),
  },
  // Rutas antiguas
  { path: 'add-connection', redirectTo: 'connections/new' },
  { path: 'connections-list', redirectTo: 'connections' },
  { path: 'start-chat', redirectTo: 'chat' },
  { path: '**', redirectTo: '' },
];
