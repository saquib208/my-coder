import subprocess
import sys

# Generate keystore with all interactive prompts provided via stdin
cmd = [
    'keytool', '-genkey', '-v',
    '-keystore', r'E:\Development\nemotron-chat-android\android-app\test-release-key.keystore',
    '-alias', 'test-key',
    '-keyalg', 'RSA',
    '-keysize', '2048',
    '-validity', '365',
    '-storepass', 'testpass',
    '-keypass', 'testpass'
]

# Provide the required inputs
inputs = '\n'.join([
    'What is your first and last name?',
    '[Unknown]: ',
    'What is the name of your organizational unit?',
    '[Unknown]: ',
    'What is the name of your organization?',
    '[Unknown]: ',
    'What is the name of your City or Locality?',
    '[Unknown]: ',
    'What is the name of your State or Province?',
    '[Unknown]: ',
    'What is the two-letter country code for this unit?',
    'US',
    'Is CN=Unknown, OU=Unknown, O=Unknown, L=Unknown, ST=Unknown, C=Unknown correct?',
    'no: ',
    'What is your first and last name?',
    'Test User',
])

try:
    result = subprocess.run(cmd, input=inputs, capture_output=True, text=True, timeout=30)
    print("STDOUT:", result.stdout)
    print("STDERR:", result.stderr)
    print("Return code:", result.returncode)
except Exception as e:
    print(f"Error: {e}")