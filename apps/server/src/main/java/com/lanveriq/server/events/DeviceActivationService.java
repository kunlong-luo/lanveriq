package com.lanveriq.server.events;

import java.time.Clock;
import java.util.Objects;
import java.util.UUID;
import com.lanveriq.server.security.MonitoringChangePublisher;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.ObjectProvider;
import com.lanveriq.server.enrollment.ReviewedDeviceCertificateRegistrationService;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Device activation service. A strictly gated HTTP route is source-ready but
 * disabled by default; Caddy mTLS and independent certificate registration
 * are mandatory before any real activation. No body/header is device identity.
 */
@Service
public class DeviceActivationService {

    private final DeviceActivationRepository repository;
    private final Clock clock;
    private final ObjectProvider<ReviewedDeviceCertificateRegistrationService> development;

    // Optional, only present when the independent monitoring gate is enabled.
    private MonitoringChangePublisher monitoring;

    @Autowired(required = false)
    void monitoringChanges(MonitoringChangePublisher publisher) {
        this.monitoring = publisher;
    }

    @Autowired
    DeviceActivationService(DeviceActivationRepository repository,
            ObjectProvider<ReviewedDeviceCertificateRegistrationService> development) {
        this.repository=Objects.requireNonNull(repository);
        this.clock=Clock.systemUTC();
        this.development=Objects.requireNonNull(development);
    }

    DeviceActivationService(DeviceActivationRepository repository) {
        this(repository, Clock.systemUTC());
    }

    DeviceActivationService(DeviceActivationRepository repository, Clock clock) {
        this.repository = Objects.requireNonNull(repository);
        this.clock = Objects.requireNonNull(clock);
        this.development = null;
    }

    @Transactional
    public DeviceActivationReceipt activate(VerifiedDeviceCertificate verifiedPeer,
                                             UUID pathDeviceId,
                                             DeviceActivationRequest request) {
        validate(verifiedPeer,pathDeviceId,request);
        repository.activate(verifiedPeer, pathDeviceId);
        if (monitoring != null) monitoring.afterCommit(pathDeviceId);
        return new DeviceActivationReceipt(1, pathDeviceId, "active",
                clock.instant(), request.requestId());
    }

    // No HTTP adapter calls this yet. Only an independently verified peer may
    // enter the development branch; the existing route retains its old scope.
    DeviceActivationReceipt activateApprovedDevelopment(VerifiedDeviceCertificate verifiedPeer,
                                                         UUID pathDeviceId,DeviceActivationRequest request,String issuer) {
        validate(verifiedPeer,pathDeviceId,request);
        var service=development==null?null:development.getIfAvailable();
        if (service==null) throw new DeviceActivationRejection(DeviceActivationRejection.Reason.DENIED);
        try {
            service.activateApprovedDevelopment(pathDeviceId,verifiedPeer.sha256Fingerprint(),issuer);
        } catch (AccessDeniedException denied) {
            throw new DeviceActivationRejection(DeviceActivationRejection.Reason.DENIED);
        }
        return new DeviceActivationReceipt(1,pathDeviceId,"active",clock.instant(),request.requestId());
    }

    private static void validate(VerifiedDeviceCertificate verifiedPeer,UUID pathDeviceId,DeviceActivationRequest request) {
        if (verifiedPeer == null || pathDeviceId == null || request == null
                || !pathDeviceId.equals(verifiedPeer.deviceId())
                || !pathDeviceId.equals(request.deviceId())
                || pathDeviceId.equals(new UUID(0L, 0L))
                || request.schemaVersion() != 1
                || request.requestId() == null
                || request.requestId().equals(new UUID(0L, 0L))
                || request.agentVersion() == null
                || !request.agentVersion().matches("[A-Za-z0-9][A-Za-z0-9._-]{0,63}")) {
            throw new DeviceActivationRejection(DeviceActivationRejection.Reason.INVALID_REQUEST);
        }
    }
}
