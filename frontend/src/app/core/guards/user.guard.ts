import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, map, of } from 'rxjs';
import { AuthService } from '../services/auth.service';

export const userGuard: CanActivateFn = (_route, state) => {
  const authService = inject(AuthService);
  const router = inject(Router);

  if (!authService.isAuthenticated()) {
    router.navigate(['/auth/login'], { queryParams: { returnUrl: state.url } });
    return false;
  }

  if (authService.currentUser()) {
    if (authService.isAdmin()) {
      router.navigate(['/admin']);
      return false;
    }
    return true;
  }

  return authService.fetchMe().pipe(
    map(user => {
      if (user.role === 'ADMIN' || user.is_superuser) {
        router.navigate(['/admin']);
        return false;
      }
      return true;
    }),
    catchError(() => {
      authService.clearSession();
      router.navigate(['/auth/login'], { queryParams: { returnUrl: state.url } });
      return of(false);
    })
  );
};
