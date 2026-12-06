import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { catchError, map, of } from 'rxjs';
import { AuthService } from '../services/auth.service';
import { NotificationService } from '../services/notification.service';

export const adminGuard: CanActivateFn = (_route, state) => {
  const authService = inject(AuthService);
  const notificationService = inject(NotificationService);
  const router = inject(Router);

  if (!authService.isAuthenticated()) {
    notificationService.showWarning(
      'Administrator Sign-In Required',
      'Please sign in with your administrator credentials to open the Admin Control Plane.'
    );
    router.navigate(['/auth/login'], { queryParams: { returnUrl: state.url } });
    return false;
  }

  if (authService.currentUser()) {
    if (!authService.isAdmin()) {
      notificationService.showError(
        'Admin Access Denied',
        'Only the dedicated administrator account can access the Admin Dashboard.',
        'ROLE: ADMIN REQUIRED'
      );
      router.navigate(['/employees']);
      return false;
    }
    return true;
  }

  return authService.fetchMe().pipe(
    map(user => {
      if (user.role === 'ADMIN' || user.is_superuser) {
        return true;
      }
      notificationService.showError(
        'Admin Access Denied',
        'Only the dedicated administrator account can access the Admin Dashboard.',
        'ROLE: ADMIN REQUIRED'
      );
      router.navigate(['/employees']);
      return false;
    }),
    catchError(() => {
      authService.clearSession();
      router.navigate(['/auth/login'], { queryParams: { returnUrl: state.url } });
      return of(false);
    })
  );
};
