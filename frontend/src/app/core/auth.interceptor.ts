import { HttpErrorResponse, HttpInterceptorFn, HttpRequest } from '@angular/common/http';
import { inject } from '@angular/core';
import { catchError, switchMap, throwError } from 'rxjs';
import { AuthService } from './auth.service';
import { API } from './models';

const PUBLIC = [`${API}/auth/login/`, `${API}/auth/register/`, `${API}/auth/refresh/`, `${API}/auth/logout/`];

function withToken(req: HttpRequest<unknown>, token: string | null) {
  return token ? req.clone({ setHeaders: { Authorization: `Bearer ${token}` } }) : req;
}

/** Añade el JWT a las peticiones de la API y lo renueva automáticamente si caduca. */
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  if (!req.url.startsWith(API) || PUBLIC.some((p) => req.url.startsWith(p)) || !auth.hasSession()) {
    return next(req);
  }

  const send = (token: string | null) =>
    next(withToken(req, token)).pipe(
      catchError((err) => {
        if (err instanceof HttpErrorResponse && err.status === 401 && token) {
          return auth.refresh().pipe(switchMap((fresh) => next(withToken(req, fresh))));
        }
        return throwError(() => err);
      }),
    );

  return auth.accessExpired() ? auth.refresh().pipe(switchMap((t) => next(withToken(req, t)))) : send(auth.accessToken);
};
