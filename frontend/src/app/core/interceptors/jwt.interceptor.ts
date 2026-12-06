import { HttpInterceptorFn, HttpErrorResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';
import { AuthService } from '../services/auth.service';

export const jwtInterceptor: HttpInterceptorFn = (req, next) => {
  const authService = inject(AuthService);
  const router = inject(Router);
  const token = authService.token();

  const outgoingReq = (token && req.url.includes('/api/v1'))
    ? req.clone({
        setHeaders: {
          Authorization: `Bearer ${token}`
        }
      })
    : req;

  return next(outgoingReq).pipe(
    catchError((err: HttpErrorResponse) => {
      if (
        err.status === 401 &&
        req.url.includes('/api/v1') &&
        !req.url.includes('/auth/login') &&
        !req.url.includes('/auth/register') &&
        !req.url.includes('/auth/google')
      ) {
        authService.clearSession();
        if (!router.url.startsWith('/auth/')) {
          router.navigate(['/auth/login']);
        }
      }
      return throwError(() => err);
    })
  );
};
