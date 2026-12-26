#include <stdint.h>
#include <stddef.h>

#ifdef _WIN32
#include <windows.h>
#include <sddl.h>

static int pipe_name(wchar_t *out, const char *path, size_t n) {
    return n < 255 && MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, path, (int)n, out, 255);
}

int64_t tf_listen(const char *path, size_t n, int first) {
    wchar_t name[256] = {0};
    if (!pipe_name(name, path, n)) return -1;
    PSECURITY_DESCRIPTOR sd = NULL;
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(
            L"D:P(A;;GA;;;OW)", SDDL_REVISION_1, &sd, NULL)) return -1;
    SECURITY_ATTRIBUTES sa = {sizeof(sa), sd, FALSE};
    DWORD flags = PIPE_ACCESS_DUPLEX | (first ? FILE_FLAG_FIRST_PIPE_INSTANCE : 0);
    HANDLE h = CreateNamedPipeW(name, flags, PIPE_TYPE_BYTE | PIPE_NOWAIT | PIPE_REJECT_REMOTE_CLIENTS,
                                PIPE_UNLIMITED_INSTANCES, 65536, 65536, 0, &sa);
    LocalFree(sd);
    return (intptr_t)h;
}

int64_t tf_connect(const char *path, size_t n) {
    wchar_t name[256] = {0};
    if (!pipe_name(name, path, n)) return -1;
    HANDLE h = CreateFileW(name, GENERIC_READ | GENERIC_WRITE, 0, NULL, OPEN_EXISTING,
                            SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, NULL);
    DWORD mode = PIPE_NOWAIT;
    if (h != INVALID_HANDLE_VALUE && !SetNamedPipeHandleState(h, &mode, NULL, NULL)) {
        CloseHandle(h);
        return -1;
    }
    return (intptr_t)h;
}

int64_t tf_accept(int64_t fd) {
    HANDLE h = (HANDLE)(intptr_t)fd;
    if (ConnectNamedPipe(h, NULL) || GetLastError() == ERROR_PIPE_CONNECTED) return fd;
    if (GetLastError() == ERROR_NO_DATA) DisconnectNamedPipe(h);
    return -1;
}

int64_t tf_read(int64_t fd, void *p, size_t n) {
    DWORD got;
    if (ReadFile((HANDLE)(intptr_t)fd, p, (DWORD)n, &got, NULL)) return got;
    return GetLastError() == ERROR_NO_DATA ? 0 : -1;
}

int64_t tf_write(int64_t fd, const void *p, size_t n) {
    DWORD sent;
    if (WriteFile((HANDLE)(intptr_t)fd, p, (DWORD)n, &sent, NULL)) return sent;
    return GetLastError() == ERROR_NO_DATA ? 0 : -1;
}

void tf_close(int64_t fd) { CloseHandle((HANDLE)(intptr_t)fd); }

#else
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <errno.h>
#include <string.h>

static int endpoint(const char *path, size_t n, int server) {
    struct sockaddr_un addr = {.sun_family = AF_UNIX};
    if (!n || n >= sizeof(addr.sun_path)) return -1;
    memcpy(addr.sun_path, path, n);
    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) return -1;
    if (fcntl(fd, F_SETFD, FD_CLOEXEC) < 0 || fcntl(fd, F_SETFL, O_NONBLOCK) < 0) goto error;
    if (server) {
        mode_t old = umask(0177);
        int rc = bind(fd, (struct sockaddr *)&addr, sizeof(addr));
        umask(old);
        if (rc || chmod(addr.sun_path, 0600) || listen(fd, 32)) goto error;
    } else if (connect(fd, (struct sockaddr *)&addr, sizeof(addr))) goto error;
    return fd;
error:
    close(fd);
    return -1;
}

int64_t tf_listen(const char *path, size_t n, int first) { (void)first; return endpoint(path, n, 1); }
int64_t tf_connect(const char *path, size_t n) { return endpoint(path, n, 0); }

int64_t tf_accept(int64_t fd) {
    int peer = accept(fd, NULL, NULL);
    if (peer < 0) return -1;
    if (fcntl(peer, F_SETFD, FD_CLOEXEC) < 0 || fcntl(peer, F_SETFL, O_NONBLOCK) < 0) {
        close(peer);
        return -1;
    }
    return peer;
}

static int64_t result(ssize_t n) {
    if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK || errno == EINTR)) return 0;
    return n > 0 ? n : -1;
}

int64_t tf_read(int64_t fd, void *p, size_t n) { return result(read(fd, p, n)); }
int64_t tf_write(int64_t fd, const void *p, size_t n) { return result(write(fd, p, n)); }
void tf_close(int64_t fd) { close(fd); }
#endif
