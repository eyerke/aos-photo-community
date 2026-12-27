#import <Foundation/Foundation.h>
#import <Security/Security.h>
#import <LocalAuthentication/LocalAuthentication.h>

// Fixed service and account. The renderer never gets to name a Keychain item.
static NSDictionary *item(void) {
#ifdef SY_KEYCHAIN_TEST
    NSString *service = [NSString stringWithFormat:@"app.aos.photo.test.%d", NSProcessInfo.processInfo.processIdentifier];
#else
    NSString *service = @"app.aos.photo.openai";
#endif
    return @{(__bridge id)kSecClass: (__bridge id)kSecClassGenericPassword,
             (__bridge id)kSecAttrService: service,
             (__bridge id)kSecAttrAccount: @"Photo critique"};
}

int32_t sy_key_save(const uint8_t *bytes, size_t length) {
    @autoreleasepool {
        NSMutableDictionary *query = [item() mutableCopy];
        query[(__bridge id)kSecAttrLabel] = @"Studio—Y Photo · OpenAI";
        query[(__bridge id)kSecValueData] = [NSData dataWithBytes:bytes length:length];
        // Never overwrite a previously saved credential.
        return SecItemAdd((__bridge CFDictionaryRef)query, NULL);
    }
}

int32_t sy_key_delete(void) {
    @autoreleasepool {
        return SecItemDelete((__bridge CFDictionaryRef)item());
    }
}

int32_t sy_key_read(uint8_t *bytes, size_t capacity) {
    @autoreleasepool {
        NSMutableDictionary *query = [item() mutableCopy];
        if (!bytes) {
            LAContext *context = [LAContext new];
            context.interactionNotAllowed = YES;
            query[(__bridge id)kSecUseAuthenticationContext] = context;
            return SecItemCopyMatching((__bridge CFDictionaryRef)query, NULL);
        }
        query[(__bridge id)kSecReturnData] = @YES;
        CFTypeRef result = NULL;
        OSStatus status = SecItemCopyMatching((__bridge CFDictionaryRef)query, &result);
        if (status != errSecSuccess) return status;
        NSData *secret = CFBridgingRelease(result);
        if (secret.length < 12 || secret.length > capacity) return errSecParam;
        [secret getBytes:bytes length:secret.length];
        return (int32_t)secret.length;
    }
}
