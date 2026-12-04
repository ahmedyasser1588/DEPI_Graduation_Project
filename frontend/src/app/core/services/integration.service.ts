import { Injectable, signal, computed } from '@angular/core';
import { Observable, of, delay, tap } from 'rxjs';
import { UserIntegration, IntegrationProvider } from '../../models';

@Injectable({
  providedIn: 'root'
})
export class IntegrationService {
  private integrationsSignal = signal<UserIntegration[]>([
    {
      provider: 'NOTION',
      status: 'CONNECTED',
      account_name: 'Daz Apparel HQ (Notion)',
      config: { default_database: 'Company Deliverables & Sprints' },
      last_synced: new Date().toISOString()
    },
    {
      provider: 'GOOGLE_DRIVE',
      status: 'DISCONNECTED',
      account_name: undefined
    },
    {
      provider: 'WHATSAPP',
      status: 'CONNECTED',
      account_name: '+1 (555) 019-2834 (Verified)',
      config: { alerts_enabled: true }
    },
    {
      provider: 'SLACK',
      status: 'DISCONNECTED',
      account_name: undefined
    }
  ]);

  readonly integrations = computed(() => this.integrationsSignal());

  connect(provider: IntegrationProvider, accountName: string): Observable<boolean> {
    return of(true).pipe(
      delay(400),
      tap(() => {
        this.integrationsSignal.update(list =>
          list.map(i =>
            i.provider === provider
              ? { ...i, status: 'CONNECTED', account_name: accountName, last_synced: new Date().toISOString() }
              : i
          )
        );
      })
    );
  }

  disconnect(provider: IntegrationProvider): Observable<boolean> {
    this.integrationsSignal.update(list =>
      list.map(i => (i.provider === provider ? { ...i, status: 'DISCONNECTED', account_name: undefined } : i))
    );
    return of(true);
  }
}
