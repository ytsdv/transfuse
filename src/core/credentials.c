#include <stdint.h>
#include <string.h>
#include <stdlib.h>

#if defined(__APPLE__)
#include <Security/Security.h>

static int access_item(int op, const char *key, void *bytes, size_t n) {
    CFStringRef account = CFStringCreateWithCString(NULL, key, kCFStringEncodingUTF8);
    if (!account) return -1;
    CFMutableDictionaryRef q = CFDictionaryCreateMutable(NULL, 0,
        &kCFTypeDictionaryKeyCallBacks, &kCFTypeDictionaryValueCallBacks);
    CFDictionarySetValue(q, kSecClass, kSecClassGenericPassword);
    CFDictionarySetValue(q, kSecAttrService, CFSTR("dev.transfuse"));
    CFDictionarySetValue(q, kSecAttrAccount, account);
    CFRelease(account);
    int rc = -1;
    if (op == 0) {
        CFDataRef data = NULL;
        CFDictionarySetValue(q, kSecReturnData, kCFBooleanTrue);
        if (!SecItemCopyMatching(q, (CFTypeRef *)&data)) {
            if ((size_t)CFDataGetLength(data) <= n) {
                rc = (int)CFDataGetLength(data);
                memcpy(bytes, CFDataGetBytePtr(data), rc);
            }
            CFRelease(data);
        }
    } else if (op == 1) {
        CFDataRef data = CFDataCreate(NULL, bytes, n);
        CFDictionarySetValue(q, kSecValueData, data);
        rc = SecItemAdd(q, NULL);
        CFRelease(data);
    } else rc = SecItemDelete(q);
    CFRelease(q);
    return rc;
}
#elif defined(_WIN32)
#include <windows.h>
#include <wincred.h>
#include <sddl.h>

static int access_item(int op, const char *key, void *bytes, size_t n) {
    WCHAR name[128] = L"transfuse/";
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, key, -1, name+10, 118)) return -1;
    if (op == 2) return CredDeleteW(name, CRED_TYPE_GENERIC, 0) ? 0 : -1;
    if (op == 1) {
        CREDENTIALW item = {0};
        item.Type = CRED_TYPE_GENERIC;
        item.TargetName = name;
        item.CredentialBlob = bytes;
        item.CredentialBlobSize = (DWORD)n;
        item.Persist = CRED_PERSIST_LOCAL_MACHINE;
        return CredWriteW(&item, 0) ? 0 : -1;
    }
    PCREDENTIALW item;
    if (!CredReadW(name, CRED_TYPE_GENERIC, 0, &item)) return -1;
    int rc = -1;
    if (item->CredentialBlobSize <= n) {
        rc = (int)item->CredentialBlobSize;
        memcpy(bytes, item->CredentialBlob, rc);
    }
    CredFree(item);
    return rc;
}
#else
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>
#include <errno.h>
extern char **environ;

static int access_item(int op, const char *key, void *bytes, size_t n) {
    char *args[] = {"/usr/bin/secret-tool", op == 0 ? "lookup" : "clear",
        "service", "transfuse", "account", (char *)key, NULL, NULL};
    if (op == 1) {
        memmove(args+3, args+2, 5*sizeof(char *));
        args[1] = "store";
        args[2] = "--label=Transfuse";
    }
    int fds[2];
    if (pipe(fds)) return -1;
    int input = op == 1;
    posix_spawn_file_actions_t actions;
    posix_spawn_file_actions_init(&actions);
    posix_spawn_file_actions_adddup2(&actions, fds[!input], input ? 0 : 1);
    posix_spawn_file_actions_addclose(&actions, fds[input]);
    posix_spawn_file_actions_addclose(&actions, fds[!input]);
    pid_t pid;
    int err = posix_spawn(&pid, args[0], &actions, NULL, args, environ);
    posix_spawn_file_actions_destroy(&actions);
    close(fds[!input]);
    if (err) { close(fds[input]); return -1; }
    size_t off = 0;
    while (off < n) {
        ssize_t got = input ? write(fds[1], (char *)bytes+off, n-off)
                            : read(fds[0], (char *)bytes+off, n-off);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) break;
        off += got;
    }
    close(fds[input]);
    int status;
    while (waitpid(pid, &status, 0) < 0) if (errno != EINTR) return -1;
    if (!WIFEXITED(status) || WEXITSTATUS(status)) return -1;
    return input ? (off == n ? 0 : -1) : (int)off;
}
#endif

int32_t tf_vault(int32_t op, const char *id, size_t len, void *data, size_t n) {
    char key[64] = {0};
    if (!len || len >= sizeof(key) || memchr(id, 0, len)) return -1;
    memcpy(key, id, len);
    return access_item(op, key, data, n);
}

int32_t tf_private(const char *path, size_t n) {
#ifdef _WIN32
    WCHAR name[32768] = {0};
    PSECURITY_DESCRIPTOR sd = NULL;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, (int)n, name, 32767) ||
        !ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;;FA;;;OW)", SDDL_REVISION_1, &sd, NULL)) return 0;
    BOOL ok = SetFileSecurityW(name, DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION, sd);
    LocalFree(sd);
    return ok;
#else
    (void)path; (void)n;
    return 1;
#endif
}
