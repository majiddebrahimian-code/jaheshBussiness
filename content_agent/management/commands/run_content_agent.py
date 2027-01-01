import logging
import time
from django.core.management.base import BaseCommand
from django.db import close_old_connections
from content_agent.models import SourceAccount
from content_agent.services.scheduler import execute, positive_setting

logger = logging.getLogger(__name__)

class Command(BaseCommand):
    help = 'Run the content agent for active accounts, once or continuously.'

    def add_arguments(self, parser):
        parser.add_argument('--once', action='store_true')
        parser.add_argument('--account', type=int)
        parser.add_argument('--force', action='store_true', help='Ignore interval, not the active lock.')

    def handle(self, *args, **options):
        if options['force'] and not options['once']:
            raise ValueError('--force requires --once.')
        poll = positive_setting('CONTENT_AGENT_POLL_SECONDS', 60)
        while True:
            close_old_connections()
            try:
                accounts = SourceAccount.objects.filter(is_active=True)
                if options['account'] is not None:
                    accounts = accounts.filter(pk=options['account'])
                for account in accounts.iterator():
                    try:
                        result = execute(account, force=options['force'])
                        if result:
                            self.stdout.write(f'Account {account.pk}: {result["status"]} {result["report"]} {result["error"]}')
                    except Exception:
                        logger.exception('Scheduler failed for account %s.', account.pk)
            except Exception:
                logger.exception('Could not enumerate content-agent accounts.')
            finally:
                close_old_connections()
            if options['once']:
                return
            time.sleep(poll)
