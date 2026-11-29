"""Public application mode, separate from Plaid credentials and access gates."""
import os


def requested_mode(directory):
    value = None
    try:
        for line in (directory / '.env').read_text(encoding='utf-8-sig').splitlines():
            key, separator, setting = line.partition('=')
            if separator and key.strip() == 'APP_MODE':
                value = setting.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    value = os.environ.get('APP_MODE', value)
    if value is not None:
        value = value.lower()
        if value not in {'demo', 'production'}:
            raise ValueError('APP_MODE must be demo or production.')
    return value


def active_database(database):
    # Separate root also isolates BackupStore, appearance, PIN and workspace files.
    if requested_mode(database.parent.parent) != 'demo':
        return database
    root = database.parent / 'demo'
    target = root / 'data' / database.name
    if root.resolve() != database.parent.resolve() / 'demo' or not target.resolve().is_relative_to(root.resolve()):
        raise ValueError('Demo storage must remain inside its separate data/demo directory.')
    if target.exists() and database.exists() and target.samefile(database):
        raise ValueError('Demo storage cannot point to the Production database.')
    return target


def startup_enabled(directory):
    if requested_mode(directory) == 'demo':
        return False
    value = 'true'
    try:
        for line in (directory / '.env').read_text(encoding='utf-8-sig').splitlines():
            key, separator, setting = line.partition('=')
            if separator and key.strip() == 'APP_STARTUP_ENABLED':
                value = setting.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    value = os.environ.get('APP_STARTUP_ENABLED', value).lower()
    if value not in {'true', 'false'}:
        raise ValueError('APP_STARTUP_ENABLED must be true or false.')
    return value == 'true'


def application_config(directory):
    mode = requested_mode(directory)
    if mode:
        return {'environment': mode, 'unified': True, 'sandbox_enabled': False, 'demo': mode == 'demo'}
    value = None
    try:
        for line in (directory / '.env').read_text(encoding='utf-8-sig').splitlines():
            key, separator, setting = line.partition('=')
            if separator and key.strip() == 'APP_ENV':
                value = setting.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    value = os.environ.get('APP_ENV', value or 'development').lower()
    if value not in {'development', 'production'}:
        raise ValueError('APP_ENV must be development or production.')
    return {'environment': value, 'unified': value == 'production', 'sandbox_enabled': value == 'development'}
