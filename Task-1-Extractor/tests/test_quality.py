"""Source-unit and association regressions; no model or network required."""
import pytest

from src.task1.consolidation import consolidate_kdes
from src.task1.quality import RequirementValidator
from src.task1.schemas import Element


OWNERSHIP = '3.17 Ensure that the daemon.json file ownership is set to root:root (Manual)'
PERMISSIONS = '3.18 Ensure that daemon.json file permissions are set to 644 or more restrictive (Manual)'
SOURCE = ('[Page 1]\n3.17 Ensure that the daemon.json file ownership is set to\n'
          'root:root (Manual)\n\nProfile Applicability:\nLevel 1\n\n'
          'Audit:\nThis should return whether the configured root directory is a mount point.\n\n'
          '3.18 Ensure that daemon.json file permissions are set to 644\n'
          'or more restrictive (Manual)\n\nDescription:\nThe ownership is described elsewhere.\n')


@pytest.mark.parametrize('quote', [
    'root:root (Manual)',
    '644 or more restrictive (Manual)',
    '3.17 Ensure that the daemon.json file ownership is set to',
    '3.18 Ensure that daemon.json file permissions are set to 644',
    'Ensure that daemon.json file permissions are set to 644',
    'This should return whether the configured root directory is a mount point.',
])
def test_fragments_and_audit_explanations_are_rejected(quote):
    assert RequirementValidator(SOURCE).assess('daemon.json file ownership', quote).requirement is None


def test_wrapped_complete_requirement_restores_existing_identifier():
    quote = 'Ensure that the daemon.json file ownership is set to root:root'
    decision = RequirementValidator(SOURCE).assess('daemon.json ownership', quote)
    assert decision.requirement == OWNERSHIP
    assert decision.reason == 'accepted'


@pytest.mark.parametrize('name,quote', [
    ('daemon.json permissions', OWNERSHIP),
    ('Container log files', OWNERSHIP),
    ('Socket ownership', OWNERSHIP),
    ('daemon.json ownership', PERMISSIONS),
    ('3.17', OWNERSHIP),
    ('Ensure that daemon.json is protected', OWNERSHIP),
])
def test_locally_unsupported_associations_are_rejected(name, quote):
    # Presence of "ownership" elsewhere in SOURCE must not support permissions.
    decision = RequirementValidator(SOURCE).assess(name, quote)
    assert decision.requirement is None
    assert decision.reason == 'unsupported-kde-association'


@pytest.mark.parametrize('name,quote', [
    ('daemon.json ownership', OWNERSHIP),
    ('daemon.json file permission', PERMISSIONS),
    ('daemon.json file', OWNERSHIP),
])
def test_supported_specific_entities_and_settings_are_retained(name, quote):
    assert RequirementValidator(SOURCE).assess(name, quote).requirement == quote


def test_one_kde_keeps_multiple_complete_supported_requirements():
    result = consolidate_kdes([Element('daemon.json file', (OWNERSHIP, PERMISSIONS, 'root:root (Manual)'))],
                              source_text=SOURCE)
    assert result == (Element('daemon.json file', (OWNERSHIP, PERMISSIONS)),)


def test_identical_body_under_different_identifiers_is_ambiguous():
    source = '1.1 Restrict daemon access.\n1.2 Restrict daemon access.'
    validator = RequirementValidator(source)
    assert validator.assess('Daemon access', 'Restrict daemon access.').reason == 'ambiguous-source-directive'
    assert validator.assess('Daemon access', '1.1 Restrict daemon access.').requirement == '1.1 Restrict daemon access.'


def test_qualification_and_negation_cannot_be_dropped():
    source = '5.1 Ensure that privileged containers are not used unless explicitly authorized (Manual)'
    validator = RequirementValidator(source)
    assert validator.assess('Privileged containers', source).requirement == source
    assert validator.assess('Privileged containers', 'Ensure that privileged containers are not used').requirement is None
    assert validator.assess('Privileged containers', 'privileged containers').requirement is None


def test_actions_in_audit_instructions_are_not_controls():
    source = 'Audit:\n1. Check daemon access.\n\nRemediation:\nRestrict daemon access.'
    validator = RequirementValidator(source)
    assert validator.assess('Daemon access', '1. Check daemon access.').requirement is None
    assert validator.assess('Daemon access', 'Restrict daemon access.').requirement == 'Restrict daemon access.'


def test_complete_modal_and_conditional_directives():
    source = 'Remediation:\nContainer logs must be retained for seven days.\n\nIf a daemon socket is exposed, restrict daemon socket access.'
    validator = RequirementValidator(source)
    assert validator.assess('Container logs', 'Container logs must be retained for seven days.').requirement
    full = 'If a daemon socket is exposed, restrict daemon socket access.'
    assert validator.assess('Daemon socket', full).requirement == full
    # No suffix-only shortcut drops the condition, even when it sounds actionable.
    assert validator.assess('Daemon socket', 'restrict daemon socket access.').requirement is None


@pytest.mark.parametrize('name,requirement', [
    ('File mode 600', '1.1 Set file mode to 644.'),
    ('File ownership root:root', '1.1 Set file ownership to root:docker.'),
    ('/etc/Docker/config permissions', '1.1 Restrict /etc/docker/config permissions.'),
    ('--User option', '1.1 Restrict the --user option.'),
    ('`USER` setting', '1.1 Protect the user setting.'),
])
def test_values_paths_and_flags_cannot_be_swapped(name, requirement):
    assert RequirementValidator(requirement).assess(name, requirement).requirement is None


def test_explanation_is_not_normative_even_without_audit_heading():
    quote = 'This should return whether the configured root directory is a mount point.'
    assert RequirementValidator(quote).assess('Root directory mount point', quote).requirement is None


def test_reviewed_mount_point_yaml_regression():
    title = '1.1.1 Ensure a separate partition for containers has been created (Manual)'
    explanation = 'This should return whether the configured root directory is a mount point.'
    source = title + '\n\nAudit:\n' + explanation
    entries = [
        Element('Docker Root Partition Mount Point', (explanation,)),
        Element('DockerRootDir', ('1.1.1 Ensure a separate partition for containers has been created',)),
        Element('Container partition', ('Ensure a separate partition for containers has been created',)),
    ]
    assert consolidate_kdes(entries, source_text=source) == (Element('Container partition', (title,)),)


def test_nominal_description_is_not_an_imperative():
    text = 'Use of container namespaces is described in this section.'
    assert RequirementValidator(text).assess('Container namespaces', text).requirement is None


@pytest.mark.parametrize('directive', [
    'For new installations, you should create a separate partition for the /var/lib/docker mount point.',
    'If a daemon socket is exposed, restrict daemon socket access.',
    'Container logs must be retained for seven days.',
])
def test_complete_directive_cannot_be_used_as_a_kde_name(directive):
    decision = RequirementValidator(directive).assess(directive, directive)
    assert decision.requirement is None
    assert decision.reason == 'unsupported-kde-association'


@pytest.mark.parametrize('value', ['644', '0600', '1000:1000', '/etc/docker', '--user=1000', '`to`'])
def test_numeric_and_technical_endings_are_complete(value):
    requirement = f'1.1 Set file permissions to {value}.'
    assert RequirementValidator(requirement).assess('File permissions', requirement).requirement == requirement


@pytest.mark.parametrize('name,requirement', [
    ('Audit logs', '1.1 Retain audit logs for seven days.'),
    ('Audit log configuration', '1.1 Protect the audit log configuration.'),
    ('Run configuration', '1.1 Protect the run configuration.'),
])
def test_action_homonyms_in_supported_entity_names(name, requirement):
    assert RequirementValidator(requirement).assess(name, requirement).requirement == requirement


@pytest.mark.parametrize('gap', ['\n[Page 2]\n', '\n\nPage 1\n\n[Page 2]\n\n'])
@pytest.mark.parametrize('prefix', [
    '1.1 Ensure privileged containers are not used',
    '1.1 Ensure privileged containers are not used.',
    'Privileged containers must not be used.',
])
def test_cross_page_conditions_cannot_be_dropped(gap, prefix):
    continuation = 'Unless explicitly authorized (Manual)'
    source = '[Page 1]\n' + prefix + gap + continuation
    validator = RequirementValidator(source)
    assert validator.assess('Privileged containers', prefix).requirement is None
    complete = prefix + ' ' + continuation
    assert validator.assess('Privileged containers', complete).requirement == complete


def test_cross_page_numeric_value_is_preserved():
    source = '[Page 1]\n1.1 Set file permissions to\n\n[Page 2]\n644.\n\nAudit:\nCheck the file.'
    complete = '1.1 Set file permissions to 644.'
    validator = RequirementValidator(source)
    assert validator.assess('File permissions', complete).requirement == complete
    assert validator.assess('File permissions', '1.1 Set file permissions to').requirement is None


def test_page_boundary_does_not_join_separate_recommendations():
    first = '1.1 Retain audit logs for seven days. (Manual)'
    second = '1.2 Protect log files. (Manual)'
    validator = RequirementValidator('[Page 1]\n' + first + '\n\n[Page 2]\n' + second)
    assert validator.assess('Audit logs', first).requirement == first
    assert validator.assess('Log files', second).requirement == second


@pytest.mark.parametrize('after', ['', '1.2 Restrict daemon access.', '[Page 3]\nunless explicitly authorized'])
def test_uncertain_page_tail_is_not_accepted_alone(after):
    prefix = '1.1 Ensure privileged containers are not used'
    validator = RequirementValidator('[Page 1]\n' + prefix + '\n\n[Page 2]\n' + after)
    assert validator.assess('Privileged containers', prefix).requirement is None


def test_real_pdf_page_extraction_preserves_qualified_requirement(tmp_path):
    import pymupdf
    from src.task1.pdf import validate_and_extract_pdfs

    prefix = '1.1 Ensure privileged containers are not used'
    suffix = 'unless explicitly authorized (Manual)'
    path = tmp_path / 'continued.pdf'
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), prefix)
        pdf.new_page().insert_text((72, 72), suffix)
        pdf.save(path)
    documents = validate_and_extract_pdfs([path, path])
    for document in documents:
        assert len(document.pages) == 2
        complete = prefix + ' ' + suffix
        entries = [Element('Privileged containers', (prefix, complete))]
        assert consolidate_kdes(entries, source_text=document.text) == (
            Element('Privileged containers', (complete,)),
        )


def test_copied_action_phrase_after_negation_is_not_an_entity():
    requirement = '1.1 Do not set file permissions to 777.'
    assert RequirementValidator(requirement).assess('Set file permissions', requirement).requirement is None


@pytest.mark.parametrize('name,requirement', [
    ('Docker daemon activities', 'Audit all Docker daemon activities.'),
    ('/etc/docker', 'Audit /etc/docker.'),
    ('Docker daemon log level', 'Set Docker daemon log level to info.'),
    ('Experimental features', 'Experimental features should not be enabled in production.'),
    ('swarm node certificates', 'You should rotate swarm node certificates in line with your organizational security policy.'),
])
def test_explicit_controls_in_description_are_not_discarded(name, requirement):
    source = 'Description:\n' + requirement + '\n\nRationale:\nThis explains the control.'
    assert RequirementValidator(source).assess(name, requirement).requirement == requirement


def test_remediation_command_continuation_preserves_value_and_condition():
    source = ('Remediation:\nIf the file exists, you should add a rule for it.\n'
              'For example:\nAdd the line below to the /etc/audit/audit.rules file:\n\n'
              '-w /var/run/docker.sock -k docker\n\nThen restart the audit daemon.')
    complete = ('If the file exists, you should add a rule for it. For example: '
                'Add the line below to the /etc/audit/audit.rules file: -w /var/run/docker.sock -k docker')
    validator = RequirementValidator(source)
    assert validator.assess('audit.rules', complete).requirement == complete
    assert validator.assess('audit.rules', 'Add the line below to the /etc/audit/audit.rules file:').requirement is None
    assert validator.assess('audit.rules', 'Add the line below to the /etc/audit/audit.rules file: -w /var/run/docker.sock -k docker').requirement is None


@pytest.mark.parametrize('name,requirement', [
    ('Image scanning and rebuilding', '4.4 Ensure images are scanned and rebuilt to include security patches (Manual)'),
    ('Incoming container traffic binding', '5.14 Ensure that incoming container traffic is bound to a specific host interface (Manual)'),
    ('Swarm autolock', '7.5 Ensure that swarm manager is run in auto-lock mode (Manual)'),
    ('ReadonlyRootfs', "5.13 Ensure that the container's root filesystem is mounted as read only (Manual)"),
    ('Device Access', '5.18 Ensure that host devices are not directly exposed to containers (Manual)'),
])
def test_supported_inflections_are_not_mistaken_for_different_concepts(name, requirement):
    assert RequirementValidator(requirement).assess(name, requirement).requirement == requirement


@pytest.mark.parametrize('name,requirement', [
    ('secrets are not stored in Dockerfiles', '4.10 Ensure secrets are not stored in Dockerfiles (Manual)'),
    ('COPY is used instead of ADD in Dockerfiles', '4.9 Ensure that COPY is used instead of ADD in Dockerfiles (Manual)'),
    ('setuid and setgid permissions are removed', '4.8 Ensure setuid and setgid permissions are removed (Manual)'),
])
def test_predicate_sentences_cannot_be_kde_names(name, requirement):
    assert RequirementValidator(requirement).assess(name, requirement).requirement is None


def test_description_default_behavior_is_not_a_control():
    text = 'By default, /var/lib/docker should be mounted under either the / or /var partitions.'
    assert RequirementValidator('Description:\n' + text).assess('/var/lib/docker', text).requirement is None


def test_later_exception_in_description_cannot_be_omitted():
    directive = 'You should enable user namespace support in Docker daemon.'
    explanation = 'This recommendation is beneficial for containers without a user.'
    exception = 'If containers have a non-root user, this recommendation may be skipped.'
    source = 'Description:\n' + ' '.join([directive, explanation, exception])
    validator = RequirementValidator(source)
    assert validator.assess('User namespace support', directive).requirement is None
    assert validator.assess('User namespace support', ' '.join([directive, explanation, exception])).requirement


def test_simple_remediation_parameter_instruction_is_retained():
    requirement = 'You should not pass --experimental as a runtime parameter to the Docker daemon on production systems.'
    assert RequirementValidator('Remediation:\n' + requirement).assess('--experimental', requirement).requirement == requirement


@pytest.mark.parametrize('path', ['/etc/docker', '/etc/is/config', '/etc/docker/daemon.json'])
def test_technical_paths_allow_sentence_punctuation_without_becoming_clauses(path):
    requirement = f'1.1 Protect {path}.'
    assert RequirementValidator(requirement).assess(path, requirement).requirement == requirement


def test_technical_path_prefix_cannot_match_a_different_file_extension():
    requirement = '1.1 Protect /etc/docker.json.'
    assert RequirementValidator(requirement).assess('/etc/docker', requirement).requirement is None


@pytest.mark.parametrize('text', [
    'Mount propagation mode allows mounting volumes in shared, slave or private mode on a container.',
    'Audit logs are described in this section.',
    'All CIS Benchmarks focus on technical settings, and they should be used with cyber hygiene tasks.',
])
def test_descriptive_subjects_are_not_action_verbs_or_explicit_controls(text):
    assert RequirementValidator('Description:\n' + text).directives == ()


def test_configuration_value_after_lead_in_is_not_omitted():
    prefix = 'Ensure that the Docker daemon configuration file has the following configuration included'
    source = 'Remediation:\n' + prefix + '\n\n"log-level": "info"\n\nDefault Value:\nDefault text.'
    validator = RequirementValidator(source)
    complete = prefix + ' "log-level": "info"'
    assert validator.assess('Docker daemon configuration', prefix).requirement is None
    assert validator.assess('Docker daemon configuration', complete).requirement == complete


def test_example_lead_in_is_not_accepted_without_its_command():
    text = '5. Start your Docker container using the security options. For example,'
    assert RequirementValidator('Remediation:\n' + text).directives == ()


def test_subjectless_modal_fragment_is_rejected_without_an_exception():
    assert RequirementValidator('Must be protected.').directives == ()


@pytest.mark.parametrize('name,requirement', [
    ('ReadonlyRootfs', '1.1 Ensure the root filesystem is writable.'),
    ('Device permissions', '1.1 Ensure host devices are not exposed to containers.'),
    ('Device access', '1.1 Restrict device ownership to root.'),
    ('Device access', '1.1 Restrict network ports exposed to containers.'),
])
def test_resource_aliases_do_not_conflate_different_settings(name, requirement):
    assert RequirementValidator(requirement).assess(name, requirement).requirement is None


def test_complete_unconditional_remediation_example_is_eligible():
    command = 'Add the line below to the /etc/audit/rules.d/audit.rules file: -w /usr/bin/dockerd -k docker'
    source = ('Remediation:\nYou should add rules for the Docker daemon.\n'
              'For example:\n' + command.replace(': -w', ':\n\n-w'))
    validator = RequirementValidator(source)
    assert validator.assess('audit.rules', command).requirement == command
    assert validator.assess('audit.rules', command.split(':')[0] + ':').requirement is None


@pytest.mark.parametrize('condition', [
    'If the file exists, you should add rules for the Docker daemon.',
    'You should add rules for the Docker daemon only if the file exists.',
    'You should add rules for the Docker daemon unless explicitly authorized.',
])
def test_example_cannot_discard_earlier_condition(condition):
    command = 'Add the line below to /etc/audit/audit.rules: -w /usr/bin/dockerd -k docker'
    validator = RequirementValidator('Remediation:\n' + condition + ' For example: ' + command)
    assert validator.assess('audit.rules', command).requirement is None
    complete = condition + ' For example: ' + command
    assert validator.assess('audit.rules', complete).requirement == complete


def test_sequenced_remediation_command_keeps_actual_command_value():
    lead_in = 'Then, restart the audit daemon using the following command'
    complete = lead_in + ' systemctl restart auditd'
    validator = RequirementValidator('Remediation:\n' + lead_in + '\n\nsystemctl restart auditd')
    assert validator.assess('audit daemon', complete).requirement == complete
    assert validator.assess('audit daemon', lead_in).requirement is None


def test_period_does_not_make_missing_command_complete():
    lead_in = 'You should execute the command below.'
    assert RequirementValidator('Remediation:\n' + lead_in).directives == ()
    complete = lead_in + ' chmod 644 /etc/docker/daemon.json'
    validator = RequirementValidator('Remediation:\n' + lead_in + '\n\nchmod 644 /etc/docker/daemon.json')
    assert validator.assess('/etc/docker/daemon.json', complete).requirement == complete
    assert validator.assess('command', lead_in).requirement is None


@pytest.mark.parametrize('name,requirement', [
    ('sshd', 'The SSH daemon should not be running within the container.'),
    ('SSHD', 'The SSH daemon should not be running within the container.'),
    ('SSH daemon', '5.7 Ensure that sshd is not run within containers (Manual)'),
])
def test_ssh_daemon_and_sshd_are_supported_entity_names(name, requirement):
    validator = RequirementValidator(requirement)
    assert validator.assess(name, requirement).requirement == requirement
    assert consolidate_kdes([Element(name, (requirement,))], source_text=requirement) == (
        Element(name, (requirement,)),
    )


@pytest.mark.parametrize('name', [
    'SSH client', 'SSH daemon ownership', 'sshd_config', '/usr/sbin/sshd', '`sshd`',
])
def test_sshd_equivalence_does_not_invent_resources_or_literal_identifiers(name):
    requirement = 'The SSH daemon should not be running within the container.'
    assert RequirementValidator(requirement).assess(name, requirement).requirement is None


def test_sshd_equivalence_does_not_accept_reversed_or_truncated_requirements():
    requirement = 'The SSH daemon should not be running within the container.'
    validator = RequirementValidator(requirement)
    for response in ('Run SSH daemon within container', 'not running',
                     'The SSH daemon should be running within the container.'):
        assert validator.assess('sshd', response).requirement is None


@pytest.mark.parametrize('name', ['AppArmor', 'apparmor', 'APPARMOR', 'App Armor'])
def test_apparmor_case_variants_match_the_same_product(name):
    requirement = '5.2 Ensure that, if applicable, an AppArmor Profile is enabled (Manual)'
    assert RequirementValidator(requirement).assess(name, requirement).requirement == requirement


@pytest.mark.parametrize('name', ['Seccomp profile', 'AppArmor ownership'])
def test_apparmor_case_normalization_does_not_accept_unrelated_associations(name):
    requirement = '5.2 Ensure that, if applicable, an AppArmor Profile is enabled (Manual)'
    assert RequirementValidator(requirement).assess(name, requirement).requirement is None


@pytest.mark.parametrize('name,requirement', [
    ('Add the line below to the /etc/audit/audit.rules file:',
     'Add the line below to the /etc/audit/audit.rules file: -w /usr/bin/containerd -k docker'),
    ('Ensure', '3.1 Ensure that Docker socket permissions are restricted.'),
    ('chmod 644 /etc/default/docker', 'Run chmod 644 /etc/default/docker.'),
])
def test_instruction_lead_ins_and_shell_commands_are_not_kde_names(name, requirement):
    assert RequirementValidator(requirement).assess(name, requirement).requirement is None


@pytest.mark.parametrize('name', ['ADD', 'COPY'])
def test_uppercase_dockerfile_instruction_names_remain_valid_entities(name):
    requirement = '4.9 Ensure that COPY is used instead of ADD in Dockerfiles (Manual)'
    assert RequirementValidator(requirement).assess(name, requirement).requirement == requirement


def test_action_shaped_adjective_in_resource_name_is_not_an_instruction():
    requirement = '1.1 Ensure secure shell access is restricted.'
    assert RequirementValidator(requirement).assess('Secure shell', requirement).requirement == requirement
